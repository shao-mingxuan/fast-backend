"""
菜单管理模块路由
GET    /api/system/menus        (树形)
GET    /api/system/menus/list    (平铺)
POST   /api/system/menus
PUT    /api/system/menus/:id
DELETE /api/system/menus/:id
"""

from typing import Any, Dict

from fastapi import APIRouter, Body, Depends

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import build_menu_tree, fail, success

router = APIRouter()


@router.get("")
def menu_tree(_user: dict = Depends(auth_required)):
    return success(build_menu_tree(db.menus))


@router.get("/list")
def menu_list(_user: dict = Depends(auth_required)):
    return success(db.menus)


@router.post("")
def create_menu(payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    new_menu = {
        "id": str(len(db.menus) + 1),
        "name": payload.get("name"),
        "path": payload.get("path"),
        "icon": payload.get("icon"),
        "type": payload.get("type"),
        "parentId": payload.get("parentId") or None,
        "sort": payload.get("sort") or 1,
        "visible": payload.get("visible") is not False,
    }
    db.menus.append(new_menu)
    return success(new_menu, "新增菜单成功")


@router.put("/{menu_id}")
def update_menu(menu_id: str, payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    idx = next((i for i, m in enumerate(db.menus) if m["id"] == menu_id), -1)
    if idx == -1:
        return fail("菜单不存在", 404)
    db.menus[idx] = {**db.menus[idx], **payload}
    return success(db.menus[idx], "更新菜单成功")


@router.delete("/{menu_id}")
def delete_menu(menu_id: str, _user: dict = Depends(auth_required)):
    idx = next((i for i, m in enumerate(db.menus) if m["id"] == menu_id), -1)
    if idx == -1:
        return fail("菜单不存在", 404)
    if any(m["parentId"] == menu_id for m in db.menus):
        return fail("存在子菜单，不可删除", 400)
    db.menus.pop(idx)
    return success(None, "删除菜单成功")
