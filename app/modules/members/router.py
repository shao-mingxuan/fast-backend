"""
会员管理模块路由
GET    /api/members              会员列表
GET    /api/members/stats        会员统计
GET    /api/members/:id          会员详情（含最近订单、等级权益）
POST   /api/members              新增会员
PUT    /api/members/:id          编辑会员
DELETE /api/members/:id          删除会员
POST   /api/members/:id/level    调整会员等级
POST   /api/members/:id/points   调整会员积分
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, success, today_str

router = APIRouter()


def _enrich(member: dict) -> dict:
    level = next((lv for lv in db.member_levels if lv["code"] == member.get("memberLevel")), None)
    return {
        **member,
        "levelName": level["name"] if level else "普通会员",
        "levelRank": level["rank"] if level else 1,
        "levelColor": level["color"] if level else "#8c8c8c",
        "levelDiscount": level["discount"] if level else 100,
    }


@router.get("")
def list_members(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    memberLevel: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    sortField: Optional[str] = Query(default=None),
    sortOrder: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    items = db.customers
    if keyword:
        kw = keyword.strip().lower()
        items = [
            m for m in items
            if kw in m["name"].lower()
            or kw in m.get("phone", "")
            or kw in m.get("email", "").lower()
            or kw in m.get("company", "").lower()
        ]
    if memberLevel:
        items = [m for m in items if m.get("memberLevel") == memberLevel]
    if status:
        items = [m for m in items if m.get("status") == status]
    if source:
        items = [m for m in items if m.get("source") == source]
    if sortField in ("totalPurchase", "growth", "points", "orderCount"):
        items = sorted(items, key=lambda m: m.get(sortField, 0), reverse=(sortOrder == "desc"))

    try:
        current_num = int(current or 1)
        page_size = int(pageSize or 20)
    except (TypeError, ValueError):
        current_num, page_size = 1, 20
    start = (current_num - 1) * page_size
    end = start + page_size
    return success({
        "list": [_enrich(m) for m in items[start:end]],
        "total": len(items),
        "current": current_num,
        "pageSize": page_size,
    })


@router.get("/stats")
def member_stats(_user: dict = Depends(auth_required)):
    by_level = []
    for lv in sorted(db.member_levels, key=lambda x: x["rank"]):
        count = sum(1 for m in db.customers if m.get("memberLevel") == lv["code"])
        by_level.append({"code": lv["code"], "name": lv["name"], "color": lv["color"], "count": count})
    high_rank_codes = {lv["code"] for lv in db.member_levels if lv["rank"] >= 3}
    month_prefix = _month_prefix()
    return success({
        "total": len(db.customers),
        "active": sum(1 for m in db.customers if m.get("status") == "active"),
        "highLevel": sum(1 for m in db.customers if m.get("memberLevel") in high_rank_codes),
        "newThisMonth": sum(1 for m in db.customers if m.get("createdAt", "").startswith(month_prefix)),
        "totalPurchase": round(sum(m.get("totalPurchase", 0) for m in db.customers), 2),
        "totalPoints": sum(m.get("points", 0) for m in db.customers),
        "levelDistribution": by_level,
    })


def _month_prefix() -> str:
    return today_str()[:7]


@router.get("/{member_id}")
def get_member(member_id: str, _user: dict = Depends(auth_required)):
    member = next((m for m in db.customers if m["id"] == member_id), None)
    if not member:
        return fail("会员不存在", 404)
    recent_orders = [o for o in db.orders if o.get("customerId") == member_id][:8]
    return success({**_enrich(member), "recentOrders": recent_orders})


@router.post("")
def create_member(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    if not payload.get("name"):
        return fail("请输入会员姓名", 400)
    seq = max([int(m["id"]) for m in db.customers] + [0]) + 1
    level_code = payload.get("memberLevel") or "normal"
    member = {
        "id": str(seq),
        "name": payload["name"],
        "company": payload.get("company") or "",
        "email": payload.get("email") or "",
        "phone": payload.get("phone") or "",
        "level": level_code,
        "memberLevel": level_code,
        "growth": int(payload.get("growth") or 0),
        "points": int(payload.get("points") or 0),
        "orderCount": 0,
        "status": payload.get("status") or "active",
        "source": payload.get("source") or "官网",
        "lastFollowUpAt": today_str(),
        "lastOrderAt": today_str(),
        "totalPurchase": float(payload.get("totalPurchase") or 0),
        "remark": payload.get("remark") or "",
        "createdAt": today_str(),
    }
    db.customers.insert(0, member)
    add_operation_log(user.get("username", "admin"), "会员管理", "新增会员", f"会员「{member['name']}」")
    return success(member, "新增会员成功")


@router.put("/{member_id}")
def update_member(member_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    idx = next((i for i, m in enumerate(db.customers) if m["id"] == member_id), -1)
    if idx == -1:
        return fail("会员不存在", 404)
    member = db.customers[idx]
    allowed = ("name", "company", "email", "phone", "status", "source", "growth", "points",
               "totalPurchase", "remark", "memberLevel")
    for key in allowed:
        if key in payload:
            member[key] = payload[key]
    if "memberLevel" in payload:
        member["level"] = payload["memberLevel"]
    add_operation_log(user.get("username", "admin"), "会员管理", "编辑会员", f"会员「{member['name']}」")
    return success(_enrich(member), "更新会员成功")


@router.delete("/{member_id}")
def delete_member(member_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, m in enumerate(db.customers) if m["id"] == member_id), -1)
    if idx == -1:
        return fail("会员不存在", 404)
    member = db.customers.pop(idx)
    add_operation_log(user.get("username", "admin"), "会员管理", "删除会员", f"会员「{member['name']}」")
    return success(None, "删除会员成功")


@router.post("/{member_id}/level")
def change_member_level(
    member_id: str,
    payload: Dict[str, Any] = Body(default={}),
    user: dict = Depends(auth_required),
):
    member = next((m for m in db.customers if m["id"] == member_id), None)
    if not member:
        return fail("会员不存在", 404)
    level_code = payload.get("levelCode")
    level = next((lv for lv in db.member_levels if lv["code"] == level_code), None)
    if not level:
        return fail("目标等级不存在", 400)
    old_name = next((lv["name"] for lv in db.member_levels if lv["code"] == member.get("memberLevel")), "普通会员")
    member["memberLevel"] = level_code
    member["level"] = level_code
    add_operation_log(
        user.get("username", "admin"), "会员管理", "调整会员等级",
        f"会员「{member['name']}」：{old_name} → {level['name']}，原因：{payload.get('reason') or '运营调整'}",
    )
    return success(_enrich(member), f"会员等级已调整为 {level['name']}")


@router.post("/{member_id}/points")
def adjust_member_points(
    member_id: str,
    payload: Dict[str, Any] = Body(default={}),
    user: dict = Depends(auth_required),
):
    member = next((m for m in db.customers if m["id"] == member_id), None)
    if not member:
        return fail("会员不存在", 404)
    delta = int(payload.get("delta") or 0)
    if delta == 0:
        return fail("请输入积分变动值", 400)
    member["points"] = max(0, member.get("points", 0) + delta)
    add_operation_log(
        user.get("username", "admin"), "会员管理", "调整会员积分",
        f"会员「{member['name']}」积分 {'+' if delta > 0 else ''}{delta}，原因：{payload.get('reason') or '运营调整'}",
    )
    return success(_enrich(member), f"积分已调整，当前积分 {member['points']}")
