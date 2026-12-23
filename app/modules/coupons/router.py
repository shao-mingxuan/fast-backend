"""
优惠券模块路由
GET    /api/coupons                 优惠券列表
GET    /api/coupons/stats           优惠券统计
GET    /api/coupons/:id             优惠券详情
POST   /api/coupons                 新增优惠券
PUT    /api/coupons/:id             编辑优惠券
DELETE /api/coupons/:id             删除优惠券
POST   /api/coupons/:id/transition  状态流转（publish/pause/resume/end）
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success, today_str

router = APIRouter()

COUPON_TRANSITIONS = {
    "draft": {"publish": "active"},
    "active": {"pause": "paused", "end": "ended"},
    "paused": {"resume": "active", "end": "ended"},
    "ended": {},
}

ACTION_TEXT = {"publish": "发布", "pause": "暂停", "resume": "恢复", "end": "结束"}


@router.get("")
def list_coupons(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    type: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.coupons,
        current=current or 1,
        pageSize=pageSize or 20,
        name=name,
        type=type,
        status=status,
    )
    return success(result)


@router.get("/stats")
def coupon_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    for c in db.coupons:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    total_issued = sum(c["total"] for c in db.coupons)
    total_used = sum(c["used"] for c in db.coupons)
    return success({
        "total": len(db.coupons),
        "active": counts.get("active", 0),
        "paused": counts.get("paused", 0),
        "draft": counts.get("draft", 0),
        "ended": counts.get("ended", 0),
        "totalIssued": total_issued,
        "totalUsed": total_used,
        "useRate": round(total_used / total_issued * 100, 1) if total_issued else 0,
    })


@router.get("/{coupon_id}")
def get_coupon(coupon_id: str, _user: dict = Depends(auth_required)):
    coupon = next((c for c in db.coupons if c["id"] == coupon_id), None)
    if not coupon:
        return fail("优惠券不存在", 404)
    return success(coupon)


@router.post("")
def create_coupon(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    if not payload.get("name"):
        return fail("请输入优惠券名称", 400)
    seq = max([int(c["id"]) for c in db.coupons] + [0]) + 1
    now = now_str()
    coupon = {
        "id": str(seq),
        "name": payload["name"],
        "code": payload.get("code") or f"CPN{1000 + seq * 7}",
        "type": payload.get("type") or "full_reduction",
        "threshold": float(payload.get("threshold") or 0),
        "amount": float(payload.get("amount") or 0),
        "discount": int(payload.get("discount") or 100),
        "total": int(payload.get("total") or 100),
        "used": 0,
        "status": "draft",
        "startAt": payload.get("startAt") or now,
        "endAt": payload.get("endAt") or now,
        "description": payload.get("description") or "",
        "createdAt": now,
    }
    db.coupons.insert(0, coupon)
    add_operation_log(user.get("username", "admin"), "优惠券", "新增优惠券", f"优惠券「{coupon['name']}」")
    return success(coupon, "新增优惠券成功")


@router.put("/{coupon_id}")
def update_coupon(coupon_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    coupon = next((c for c in db.coupons if c["id"] == coupon_id), None)
    if not coupon:
        return fail("优惠券不存在", 404)
    allowed = ("name", "code", "type", "threshold", "amount", "discount", "total", "startAt", "endAt", "description")
    for key in allowed:
        if key in payload:
            coupon[key] = payload[key]
    if coupon["used"] > coupon["total"]:
        coupon["total"] = coupon["used"]
    add_operation_log(user.get("username", "admin"), "优惠券", "编辑优惠券", f"优惠券「{coupon['name']}」")
    return success(coupon, "更新优惠券成功")


@router.delete("/{coupon_id}")
def delete_coupon(coupon_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, c in enumerate(db.coupons) if c["id"] == coupon_id), -1)
    if idx == -1:
        return fail("优惠券不存在", 404)
    if db.coupons[idx]["status"] == "active":
        return fail("进行中的优惠券需先暂停或结束才能删除", 400)
    coupon = db.coupons.pop(idx)
    add_operation_log(user.get("username", "admin"), "优惠券", "删除优惠券", f"优惠券「{coupon['name']}」")
    return success(None, "删除优惠券成功")


@router.post("/{coupon_id}/transition")
def transition_coupon(coupon_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    coupon = next((c for c in db.coupons if c["id"] == coupon_id), None)
    if not coupon:
        return fail("优惠券不存在", 404)
    action = payload.get("action", "")
    allowed = COUPON_TRANSITIONS.get(coupon["status"], {})
    if action not in allowed:
        return fail("当前优惠券状态不允许执行该操作", 400)
    coupon["status"] = allowed[action]
    text = ACTION_TEXT.get(action, action)
    add_operation_log(user.get("username", "admin"), "优惠券", f"{text}优惠券", f"优惠券「{coupon['name']}」")
    return success(coupon, f"优惠券已{text}")
