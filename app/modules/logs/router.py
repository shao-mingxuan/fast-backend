"""
日志管理模块路由
GET    /api/logs/operation
DELETE /api/logs/operation
GET    /api/logs/login
DELETE /api/logs/login
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import paginate, success

router = APIRouter()


# ---------- 操作日志 ----------

@router.get("/operation")
def list_operation_logs(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    module: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    operator: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.operation_logs,
        current=current or 1,
        pageSize=pageSize or 20,
        module=module,
        action=action,
        operator=operator,
        status=status,
    )
    return success(result)


@router.delete("/operation")
def clear_operation_logs(_user: dict = Depends(auth_required)):
    db.operation_logs = []
    return success(None, "清空操作日志成功")


# ---------- 登录日志 ----------

@router.get("/login")
def list_login_logs(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    username: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.login_logs,
        current=current or 1,
        pageSize=pageSize or 20,
        username=username,
        status=status,
    )
    return success(result)


@router.delete("/login")
def clear_login_logs(_user: dict = Depends(auth_required)):
    db.login_logs = []
    return success(None, "清空登录日志成功")
