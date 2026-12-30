"""
Nexus Admin Backend - FastAPI 入口
"""

import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from dotenv import load_dotenv
from starlette.exceptions import HTTPException as StarletteHTTPException

load_dotenv(override=False)

from app.common.deps import AuthError
from app.common.persistence import db_persistence
from app.common.request_guard import RequestBodyLimitMiddleware, guard_request
from app.common.utils import fail, success
from app.modules.articles.router import router as articles_router
from app.modules.auth.router import router as auth_router
from app.modules.coupons.router import router as coupons_router
from app.modules.customers.router import router as customers_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.departments.router import router as departments_router
from app.modules.emails.router import router as emails_router
from app.modules.dicts.router import router as dicts_router
from app.modules.files.router import router as files_router
from app.modules.logistics.router import router as logistics_router
from app.modules.logs.router import router as logs_router
from app.modules.member_levels.router import router as member_levels_router
from app.modules.members.router import router as members_router
from app.modules.menus.router import router as menus_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.permissions.router import router as permissions_router
from app.modules.products.router import router as products_router
from app.modules.promotions.router import router as promotions_router
from app.modules.refunds.router import router as refunds_router
from app.modules.resource_analytics.router import router as resource_analytics_router
from app.modules.roles.router import router as roles_router
from app.modules.settings.router import router as settings_router
from app.modules.users.router import router as users_router

CORS_ORIGIN = os.getenv("CORS_ORIGIN", "http://localhost:3000")
# 支持通过逗号分隔配置多个前端域名，例如：https://a.vercel.app,http://localhost:3000
CORS_ORIGINS = [origin.strip() for origin in CORS_ORIGIN.split(",") if origin.strip()]
START_TIME = time.time()

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.common.utils import validate_auth_config
    from app.modules.files.router import _upload_dir

    validate_auth_config()
    if int(os.getenv("WEB_CONCURRENCY", "1")) != 1:
        raise RuntimeError("当前内存工作集仅支持单进程，请将 WEB_CONCURRENCY 设置为 1")
    production = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "production")).lower() not in {"development", "dev", "test", "local"}
    if production and not os.getenv("DATABASE_URL"):
        raise RuntimeError("生产环境必须配置 DATABASE_URL")
    await run_in_threadpool(db_persistence.initialize)
    await run_in_threadpool(_upload_dir)
    yield
    await run_in_threadpool(db_persistence.flush)
    if db_persistence.engine is not None:
        await run_in_threadpool(db_persistence.engine.dispose)


app = FastAPI(title="Nexus Admin Backend", version="2.0.0", lifespan=lifespan)

app.middleware("http")(guard_request)
app.add_middleware(RequestBodyLimitMiddleware)


# CORS 最后注册，确保位于中间件最外层，让权限拒绝、异常等提前返回的响应也带上跨域头
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "请求失败"
    return JSONResponse(status_code=exc.status_code, content=fail(message, exc.status_code), headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={**fail("请求参数不合法", 422), "data": details})


@app.exception_handler(AuthError)
async def auth_error_handler(_request: Request, exc: AuthError):
    # 与 Express 版保持一致：业务错误也返回 HTTP 200，由响应体 code 表达状态
    return JSONResponse(status_code=200, content=fail(exc.message, exc.code))


# ========================
# 注册模块路由
# ========================
app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(users_router, prefix="/api/users", tags=["users"])
app.include_router(roles_router, prefix="/api/system/roles", tags=["roles"])
app.include_router(permissions_router, prefix="/api/system/permissions", tags=["permissions"])
app.include_router(dicts_router, prefix="/api/system/dicts", tags=["dicts"])
app.include_router(departments_router, prefix="/api/system/departments", tags=["departments"])
app.include_router(menus_router, prefix="/api/system/menus", tags=["menus"])
app.include_router(dashboard_router, prefix="/api/dashboard", tags=["dashboard"])
app.include_router(orders_router, prefix="/api/orders", tags=["orders"])
app.include_router(articles_router, prefix="/api/articles", tags=["articles"])
app.include_router(customers_router, prefix="/api/customers", tags=["customers"])
app.include_router(logs_router, prefix="/api/logs", tags=["logs"])
app.include_router(products_router, prefix="/api/products", tags=["products"])
app.include_router(logistics_router, prefix="/api/logistics", tags=["logistics"])
app.include_router(payments_router, prefix="/api/payments", tags=["payments"])
app.include_router(refunds_router, prefix="/api/refunds", tags=["refunds"])
app.include_router(members_router, prefix="/api/members", tags=["members"])
app.include_router(member_levels_router, prefix="/api/member-levels", tags=["member-levels"])
app.include_router(coupons_router, prefix="/api/coupons", tags=["coupons"])
app.include_router(promotions_router, prefix="/api/promotions", tags=["promotions"])
app.include_router(settings_router, prefix="/api/settings", tags=["settings"])
app.include_router(files_router, prefix="/api/files", tags=["files"])
app.include_router(emails_router, prefix="/api/emails", tags=["emails"])
app.include_router(resource_analytics_router, prefix="/api/resource-analytics", tags=["resource-analytics"])


# ========================
# 健康检查
# ========================
@app.get("/api/health")
def health():
    return success({
        "status": "ok",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "uptime": round(time.time() - START_TIME, 3),
    })


@app.get("/api/health/ready")
def readiness():
    import tempfile
    from app.modules.files.router import _upload_dir

    checks = {"database": "memory", "storage": "unavailable"}
    ready = True
    if db_persistence.enabled and db_persistence.engine is not None:
        try:
            with db_persistence.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "unavailable"
            ready = False
    elif os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "production")).lower() not in {"development", "dev", "test", "local"}:
        checks["database"] = "unavailable"
        ready = False
    try:
        with tempfile.TemporaryFile(dir=_upload_dir()) as probe:
            probe.write(b"ready")
            probe.flush()
        checks["storage"] = "writable"
    except OSError:
        ready = False
    data = {"status": "ready" if ready else "unavailable", "checks": checks}
    return JSONResponse(status_code=200 if ready else 503, content={**(success(data) if ready else fail("依赖服务不可用", 503)), "data": data})
