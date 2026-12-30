import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.common.persistence import COLLECTIONS, PersistenceManager, app_state


def _checksum(collections: dict) -> str:
    content = json.dumps(collections, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


def backup(engine, path: Path) -> None:
    with engine.connect() as connection:
        collections = dict(connection.execute(select(app_state.c.collection, app_state.c.payload)).all())
    payload = {"version": 1, "collections": collections, "sha256": _checksum(collections)}
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as output:
        json.dump(payload, output, ensure_ascii=False)


def restore(engine, path: Path, confirmed: bool = False) -> None:
    if not confirmed:
        raise ValueError("恢复会覆盖集合数据，请先备份并显式传入 --confirm-restore")
    payload = json.loads(path.read_text())
    collections = payload.get("collections")
    if payload.get("version") != 1 or not isinstance(collections, dict) or payload.get("sha256") != _checksum(collections):
        raise ValueError("备份格式或校验和无效")
    if set(collections) != set(COLLECTIONS):
        raise ValueError("备份集合不完整或版本不兼容")
    if any(not isinstance(value, (list, dict)) for value in collections.values()):
        raise ValueError("备份集合数据格式无效")
    manager = PersistenceManager()
    manager.engine = engine
    with engine.begin() as connection:
        for name, value in collections.items():
            manager._upsert(connection, name, value)


def main() -> None:
    parser = argparse.ArgumentParser(description="备份/恢复数据库集合；不包含上传文件，恢复前必须停止服务")
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--confirm-restore", action="store_true")
    arguments = parser.parse_args()
    manager = PersistenceManager()
    engine = manager._create_engine()
    if engine is None:
        parser.error("未配置 DATABASE_URL")
    try:
        if arguments.action == "backup":
            backup(engine, arguments.path)
            print("数据库备份完成。备份含敏感业务数据，请妥善保管；上传目录需单独备份。")
        else:
            restore(engine, arguments.path, arguments.confirm_restore)
            print("数据库恢复完成。请核对上传目录后重新启动服务。")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
