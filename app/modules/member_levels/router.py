"""
会员等级模块路由
GET    /api/member-levels          会员等级列表（含会员数）
GET    /api/member-levels/:id      等级详情
POST   /api/member-levels          新增等级
PUT    /api/member-levels/:id      编辑等级
DELETE /api/member-levels/:id      删除等级
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, success, today_str

router = APIRouter()


def _with_count(level: dict) -> dict:
    return {
        **level,
        "memberCount": sum(1 for m in db.customers if m.get("memberLevel") == level["code"]),
    }


@router.get("")
def list_levels(_user: dict = Depends(auth_required)):
    levels = sorted(db.member_levels, key=lambda lv: lv["rank"])
    return success([_with_count(lv) for lv in levels])


@router.get("/{level_id}")
def get_level(level_id: str, _user: dict = Depends(auth_required)):
    level = next((lv for lv in db.member_levels if lv["id"] == level_id), None)
    if not level:
        return fail("会员等级不存在", 404)
    return success(_with_count(level))


@router.post("")
def create_level(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    if not payload.get("name") or not payload.get("code"):
        return fail("请输入等级名称与等级编码", 400)
    if any(lv["code"] == payload.get("code") for lv in db.member_levels):
        return fail("等级编码已存在", 400)
    seq = max([int(lv["id"]) for lv in db.member_levels] + [0]) + 1
    level = {
        "id": str(seq),
        "code": payload["code"],
        "name": payload["name"],
        "rank": int(payload.get("rank") or seq),
        "minGrowth": int(payload.get("minGrowth") or 0),
        "discount": int(payload.get("discount") or 100),
        "color": payload.get("color") or "#1890ff",
        "benefits": payload.get("benefits") or [],
        "description": payload.get("description") or "",
        "status": payload.get("status") or "active",
        "createdAt": today_str(),
    }
    db.member_levels.append(level)
    add_operation_log(user.get("username", "admin"), "会员等级", "新增等级", f"等级「{level['name']}」")
    return success(_with_count(level), "新增会员等级成功")


@router.put("/{level_id}")
def update_level(level_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    idx = next((i for i, lv in enumerate(db.member_levels) if lv["id"] == level_id), -1)
    if idx == -1:
        return fail("会员等级不存在", 404)
    level = db.member_levels[idx]
    allowed = ("name", "rank", "minGrowth", "discount", "color", "benefits", "description", "status")
    for key in allowed:
        if key in payload:
            level[key] = payload[key]
    add_operation_log(user.get("username", "admin"), "会员等级", "编辑等级", f"等级「{level['name']}」")
    return success(_with_count(level), "更新会员等级成功")


@router.delete("/{level_id}")
def delete_level(level_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, lv in enumerate(db.member_levels) if lv["id"] == level_id), -1)
    if idx == -1:
        return fail("会员等级不存在", 404)
    level = db.member_levels[idx]
    member_count = sum(1 for m in db.customers if m.get("memberLevel") == level["code"])
    if member_count > 0:
        return fail(f"该等级下仍有 {member_count} 位会员，无法删除", 400)
    db.member_levels.pop(idx)
    add_operation_log(user.get("username", "admin"), "会员等级", "删除等级", f"等级「{level['name']}」")
    return success(None, "删除会员等级成功")
