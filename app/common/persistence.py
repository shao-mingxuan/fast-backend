"""
数据库持久化层（Neon PostgreSQL / 本地 SQLite 可选）

现有业务逻辑仍以内存集合（db.<collection>）作为工作集，本模块负责：
1. 启动时把数据库 app_state 表中的集合数据加载回内存；首次启动自动写入种子数据
2. 写请求完成后，仅将发生变化的集合以 JSON 快照写回数据库
3. 未配置 DATABASE_URL 时自动退回纯内存模式，不影响本地开发调试

表结构：
    app_state (
        collection VARCHAR PRIMARY KEY,
        payload    JSONB NOT NULL,
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )

可通过环境变量 DATABASE_URL 配置 Neon 连接串，例如：
    postgresql://user:password@ep-xxxx-pooler.region.aws.neon.tech/neondb?sslmode=require
也支持本地验证：
    sqlite:////tmp/nexus_admin.db
"""

import hashlib
import json
import logging
import os
import threading
import time
from typing import Any, Dict, Optional

from sqlalchemy import Column, DateTime, MetaData, String, Table, create_engine, func, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.types import JSON

try:
    from dotenv import load_dotenv

    load_dotenv(override=False)
except Exception:  # pragma: no cover
    pass

try:
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.dialects.postgresql import insert as pg_insert
except Exception:  # pragma: no cover
    JSONB = None
    pg_insert = None

try:
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
except Exception:  # pragma: no cover
    sqlite_insert = None

from app.common.db import db

logger = logging.getLogger("uvicorn.error")

# 需要持久化的业务集合（refresh_tokens 仅在内存中维护）
COLLECTIONS = [
    "users",
    "permissions",
    "roles",
    "dicts",
    "departments",
    "menus",
    "settings",
    "member_levels",
    "product_categories",
    "products",
    "customers",
    "orders",
    "payments",
    "shipments",
    "refunds",
    "coupons",
    "promotions",
    "articles",
    "operation_logs",
    "login_logs",
    "files",
    "emails",
]

JSON_COLUMN_TYPE = JSON().with_variant(JSONB, "postgresql") if JSONB is not None else JSON()

metadata = MetaData()
app_state = Table(
    "app_state",
    metadata,
    Column("collection", String(64), primary_key=True),
    Column("payload", JSON_COLUMN_TYPE, nullable=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)


def _normalize_database_url(raw_url: str) -> str:
    """兼容 Neon 控制台提供的 postgres:// / postgresql:// 连接串"""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _hash_payload(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _to_json_value(payload: Any) -> Any:
    """转换为纯 JSON 结构（datetime 等非标准类型转为字符串）"""
    return json.loads(json.dumps(payload, ensure_ascii=False, default=str))


class PersistenceManager:
    def __init__(self) -> None:
        self.engine: Optional[Engine] = None
        self.enabled = False
        self.initialized = False
        self.safe_url = ""
        self._hashes: Dict[str, str] = {}
        self._lock = threading.RLock()

    # ========================
    # 引擎与初始化
    # ========================
    def _create_engine(self) -> Optional[Engine]:
        raw = os.getenv("DATABASE_URL", "").strip()
        if not raw:
            return None
        url = _normalize_database_url(raw)
        self.safe_url = make_url(url).render_as_string(hide_password=True)
        kwargs: Dict[str, Any] = {"future": True, "pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        else:
            kwargs.update({"pool_recycle": 300, "pool_size": 5, "max_overflow": 2})
        return create_engine(url, **kwargs)

    def initialize(self, reset: bool = False) -> None:
        """应用启动时调用：建表、加载已有数据，或在空库写入种子数据"""
        with self._lock:
            if self.initialized and not reset:
                return
            self.engine = self._create_engine()
            if self.engine is None:
                self.enabled = False
                self.initialized = True
                logger.info("[persistence] 未配置 DATABASE_URL，使用内存模式")
                return

            last_error: Optional[Exception] = None
            for attempt in range(1, 4):
                try:
                    self._sync_with_database(reset=reset)
                    self.enabled = True
                    self.initialized = True
                    logger.info("[persistence] 数据库已连接：%s", self.safe_url)
                    return
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    logger.warning("[persistence] 数据库连接失败（第 %s/3 次）：%s", attempt, exc)
                    time.sleep(attempt * 1.5)
            raise RuntimeError(f"数据库初始化失败，请检查 DATABASE_URL：{last_error}")

    def _sync_with_database(self, reset: bool = False) -> None:
        assert self.engine is not None
        with self.engine.begin() as conn:
            metadata.create_all(conn)
            if reset:
                conn.execute(app_state.delete())
                rows = []
            else:
                rows = conn.execute(select(app_state.c.collection, app_state.c.payload)).all()

            existing = {name: payload for name, payload in rows}

            if reset or not existing:
                # 首次启动或重置：写入当前内存中的种子数据
                self._hashes = {}
                saved = self._save_collections(conn, COLLECTIONS, force=True)
                logger.info("[persistence] 已写入初始化种子集合 %s 个", saved)
                return

            # 已有数据：回填到内存工作集
            for name in COLLECTIONS:
                if name in existing:
                    setattr(db, name, existing[name])
                    self._hashes[name] = _hash_payload(existing[name])

            # 新版本新增的集合：补充写入数据库
            missing = [name for name in COLLECTIONS if name not in existing]
            if missing:
                saved = self._save_collections(conn, missing, force=True)
                logger.info("[persistence] 已补充新集合 %s 个", saved)

    # ========================
    # 增量写回
    # ========================
    def flush(self, force: bool = False) -> int:
        """将内存中发生变化的集合写回数据库，返回本次写入的集合数量"""
        if not self.enabled or self.engine is None:
            return 0
        with self._lock:
            changed: list = []
            digests: Dict[str, str] = {}
            for name in COLLECTIONS:
                payload = getattr(db, name, None)
                digest = _hash_payload(payload)
                if force or self._hashes.get(name) != digest:
                    changed.append(name)
                    digests[name] = digest
            if not changed:
                return 0

            try:
                with self.engine.begin() as conn:
                    saved = self._save_collections(conn, changed, digests=digests)
                for name in changed:
                    self._hashes[name] = digests[name]
                return saved
            except Exception as exc:  # noqa: BLE001
                # 写库失败不回滚内存数据，保留脏标记等待下一次请求重试
                logger.error("[persistence] 写入数据库失败：%s", exc)
                return 0

    def _save_collections(self, conn, names: list, force: bool = False, digests: Optional[Dict[str, str]] = None) -> int:
        saved = 0
        for name in names:
            payload = getattr(db, name, None)
            json_value = _to_json_value(payload)
            self._upsert(conn, name, json_value)
            if digests and name in digests:
                self._hashes[name] = digests[name]
            else:
                self._hashes[name] = _hash_payload(payload)
            saved += 1
        return saved

    def _upsert(self, conn, name: str, payload: Any) -> None:
        dialect = self.engine.dialect.name if self.engine is not None else ""
        if dialect == "postgresql" and pg_insert is not None:
            stmt = pg_insert(app_state).values(collection=name, payload=payload, updated_at=func.now())
            stmt = stmt.on_conflict_do_update(
                index_elements=[app_state.c.collection],
                set_={"payload": stmt.excluded.payload, "updated_at": func.now()},
            )
            conn.execute(stmt)
        elif dialect == "sqlite" and sqlite_insert is not None:
            stmt = sqlite_insert(app_state).values(collection=name, payload=payload, updated_at=func.now())
            stmt = stmt.on_conflict_do_update(
                index_elements=[app_state.c.collection],
                set_={"payload": stmt.excluded.payload, "updated_at": func.now()},
            )
            conn.execute(stmt)
        else:
            exists = conn.execute(
                select(app_state.c.collection).where(app_state.c.collection == name)
            ).first()
            if exists:
                conn.execute(
                    app_state.update()
                    .where(app_state.c.collection == name)
                    .values(payload=payload, updated_at=func.now())
                )
            else:
                conn.execute(
                    app_state.insert().values(collection=name, payload=payload, updated_at=func.now())
                )

    # ========================
    # 运维辅助
    # ========================
    def reset_to_seed(self) -> int:
        """清空 app_state 并重新写入当前种子数据（用于演示数据重置）"""
        if self.engine is None:
            self.engine = self._create_engine()
        if self.engine is None:
            raise RuntimeError("未配置 DATABASE_URL")
        with self._lock:
            self._sync_with_database(reset=True)
            self.enabled = True
            self.initialized = True
        return len(COLLECTIONS)

    def summary(self) -> Dict[str, int]:
        result: Dict[str, int] = {}
        for name in COLLECTIONS:
            value = getattr(db, name, None)
            try:
                result[name] = len(value)
            except TypeError:
                result[name] = 1 if value else 0
        return result


db_persistence = PersistenceManager()
