"""
字典管理模块路由
GET    /api/system/dicts
GET    /api/system/dicts/:code
POST   /api/system/dicts
PUT    /api/system/dicts/:id
DELETE /api/system/dicts/:id
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import fail, paginate, success

router = APIRouter()


@router.get("")
def list_dicts(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    code: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(db.dicts, current=current or 1, pageSize=pageSize or 20, code=code, name=name)
    return success(result)


@router.get("/{code}")
def get_dict(code: str, _user: dict = Depends(auth_required)):
    record = next((d for d in db.dicts if d["code"] == code), None)
    if not record:
        return fail("字典不存在", 404)
    return success(record)


@router.post("")
def create_dict(payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    code = payload.get("code")
    if any(d["code"] == code for d in db.dicts):
        return fail("字典编码已存在", 400)
    new_dict = {
        "id": str(len(db.dicts) + 1),
        "code": code,
        "name": payload.get("name"),
        "description": payload.get("description"),
        "items": payload.get("items") or [],
    }
    db.dicts.append(new_dict)
    return success(new_dict, "新增字典成功")


@router.put("/{dict_id}")
def update_dict(dict_id: str, payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    idx = next((i for i, d in enumerate(db.dicts) if d["id"] == dict_id), -1)
    if idx == -1:
        return fail("字典不存在", 404)
    db.dicts[idx] = {**db.dicts[idx], **payload}
    return success(db.dicts[idx], "更新字典成功")


@router.delete("/{dict_id}")
def delete_dict(dict_id: str, _user: dict = Depends(auth_required)):
    idx = next((i for i, d in enumerate(db.dicts) if d["id"] == dict_id), -1)
    if idx == -1:
        return fail("字典不存在", 404)
    db.dicts.pop(idx)
    return success(None, "删除字典成功")
