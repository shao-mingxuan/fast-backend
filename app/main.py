"""
Nexus Admin Backend - FastAPI 入口
"""

import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.common.deps import AuthError
from app.common.permission_guard import check_permission
from app.common.persistence import db_persistence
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
    # 启动时加载 Neon 数据（未配置 DATABASE_URL 时使用内存模式）
    db_persistence.initialize()
    yield
    # 优雅关闭时兜底写回一次
    db_persistence.flush()


app = FastAPI(title="Nexus Admin Backend", version="2.0.0", lifespan=lifespan)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    query = request.url.query
    url = request.url.path + (f"?{query}" if query else "")
    logger.info("[%s] %s %s", datetime.now().strftime("%H:%M:%S"), request.method, url)
    return await call_next(request)


@app.middleware("http")
async def permission_guard_middleware(request: Request, call_next):
    denied = check_permission(request.method, request.url.path, request.headers.get("authorization"))
    if denied:
        return JSONResponse(status_code=200, content=fail(denied, 403))
    return await call_next(request)


@app.middleware("http")
async def persistence_middleware(request: Request, call_next):
    """写请求完成后，将发生变化的集合增量同步到数据库"""
    response = await call_next(request)
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and request.url.path.startswith("/api/")
        and db_persistence.enabled
    ):
        try:
            db_persistence.flush()
        except Exception as exc:  # noqa: BLE001
            logger.error("[persistence] 请求后持久化失败：%s", exc)
    return response


# CORS 最后注册，确保位于中间件最外层，让权限拒绝、异常等提前返回的响应也带上跨域头
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=r"https?://[^/]+\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
