"""
营销活动模块路由
GET    /api/promotions                 活动列表
GET    /api/promotions/stats           活动统计
GET    /api/promotions/:id             活动详情
POST   /api/promotions                 新增活动
PUT    /api/promotions/:id             编辑活动
DELETE /api/promotions/:id             删除活动
POST   /api/promotions/:id/transition  状态流转（publish/pause/resume/end）
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success

router = APIRouter()

PROMOTION_TRANSITIONS = {
    "draft": {"publish": "active"},
    "active": {"pause": "paused", "end": "ended"},
    "paused": {"resume": "active", "end": "ended"},
    "ended": {},
}

ACTION_TEXT = {"publish": "上线", "pause": "暂停", "resume": "恢复", "end": "结束"}


@router.get("")
def list_promotions(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    type: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.promotions,
        current=current or 1,
        pageSize=pageSize or 20,
        name=name,
        type=type,
        status=status,
    )
    return success(result)


@router.get("/stats")
def promotion_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    for p in db.promotions:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    return success({
        "total": len(db.promotions),
        "active": counts.get("active", 0),
        "paused": counts.get("paused", 0),
        "draft": counts.get("draft", 0),
        "ended": counts.get("ended", 0),
        "totalBudget": sum(p["budget"] for p in db.promotions),
        "usedBudget": sum(p["usedBudget"] for p in db.promotions),
        "totalSales": sum(p["sales"] for p in db.promotions),
    })


@router.get("/{promotion_id}")
def get_promotion(promotion_id: str, _user: dict = Depends(auth_required)):
    promotion = next((p for p in db.promotions if p["id"] == promotion_id), None)
    if not promotion:
        return fail("活动不存在", 404)
    return success(promotion)


@router.post("")
def create_promotion(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    if not payload.get("name"):
        return fail("请输入活动名称", 400)
    seq = max([int(p["id"]) for p in db.promotions] + [0]) + 1
    now = now_str()
    promotion = {
        "id": str(seq),
        "name": payload["name"],
        "type": payload.get("type") or "seckill",
        "status": "draft",
        "startAt": payload.get("startAt") or now,
        "endAt": payload.get("endAt") or now,
        "productCount": int(payload.get("productCount") or 0),
        "budget": float(payload.get("budget") or 0),
        "usedBudget": 0,
        "sales": 0,
        "description": payload.get("description") or "",
        "createdAt": now,
    }
    db.promotions.insert(0, promotion)
    add_operation_log(user.get("username", "admin"), "营销活动", "新增活动", f"活动「{promotion['name']}」")
    return success(promotion, "新增活动成功")


@router.put("/{promotion_id}")
def update_promotion(promotion_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    promotion = next((p for p in db.promotions if p["id"] == promotion_id), None)
    if not promotion:
        return fail("活动不存在", 404)
    allowed = ("name", "type", "startAt", "endAt", "productCount", "budget", "description")
    for key in allowed:
        if key in payload:
            promotion[key] = payload[key]
    add_operation_log(user.get("username", "admin"), "营销活动", "编辑活动", f"活动「{promotion['name']}」")
    return success(promotion, "更新活动成功")


@router.delete("/{promotion_id}")
def delete_promotion(promotion_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, p in enumerate(db.promotions) if p["id"] == promotion_id), -1)
    if idx == -1:
        return fail("活动不存在", 404)
    if db.promotions[idx]["status"] == "active":
        return fail("进行中的活动需先暂停或结束才能删除", 400)
    promotion = db.promotions.pop(idx)
    add_operation_log(user.get("username", "admin"), "营销活动", "删除活动", f"活动「{promotion['name']}」")
    return success(None, "删除活动成功")


@router.post("/{promotion_id}/transition")
def transition_promotion(promotion_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    promotion = next((p for p in db.promotions if p["id"] == promotion_id), None)
    if not promotion:
        return fail("活动不存在", 404)
    action = payload.get("action", "")
    allowed = PROMOTION_TRANSITIONS.get(promotion["status"], {})
    if action not in allowed:
        return fail("当前活动状态不允许执行该操作", 400)
    promotion["status"] = allowed[action]
    text = ACTION_TEXT.get(action, action)
    add_operation_log(user.get("username", "admin"), "营销活动", f"{text}活动", f"活动「{promotion['name']}」")
    return success(promotion, f"活动已{text}")
