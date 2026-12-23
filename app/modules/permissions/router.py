"""
权限管理模块路由
GET    /api/system/permissions
POST   /api/system/permissions
PUT    /api/system/permissions/:id
DELETE /api/system/permissions/:id
"""

from typing import Any, Dict

from fastapi import APIRouter, Body, Depends

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import fail, success

router = APIRouter()


@router.get("")
def list_permissions(_user: dict = Depends(auth_required)):
    return success(db.permissions)


@router.post("")
def create_permission(payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    new_perm = {"id": str(len(db.permissions) + 1), **payload}
    db.permissions.append(new_perm)
    return success(new_perm, "新增权限成功")


@router.put("/{perm_id}")
def update_permission(perm_id: str, payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    idx = next((i for i, p in enumerate(db.permissions) if p["id"] == perm_id), -1)
    if idx == -1:
        return fail("权限不存在", 404)
    db.permissions[idx] = {**db.permissions[idx], **payload}
    return success(db.permissions[idx], "更新权限成功")


@router.delete("/{perm_id}")
def delete_permission(perm_id: str, _user: dict = Depends(auth_required)):
    idx = next((i for i, p in enumerate(db.permissions) if p["id"] == perm_id), -1)
    if idx == -1:
        return fail("权限不存在", 404)
    db.permissions.pop(idx)
    return success(None, "删除权限成功")
