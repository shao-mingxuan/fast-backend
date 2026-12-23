"""
系统设置模块路由
GET /api/settings
PUT /api/settings
"""

from typing import Any, Dict

from fastapi import APIRouter, Body, Depends

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, success

router = APIRouter()


@router.get("")
def get_settings(_user: dict = Depends(auth_required)):
    return success(db.settings)


@router.put("")
def update_settings(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    db.settings.update(payload)
    add_operation_log(user.get("username", "admin"), "系统配置", "修改系统设置", "更新系统参数配置")
    return success(db.settings, "系统设置已保存")
