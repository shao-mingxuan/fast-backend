"""
退款售后模块路由
GET    /api/refunds                 退款单列表
GET    /api/refunds/stats           退款统计
GET    /api/refunds/:id             退款单详情
POST   /api/refunds                 为订单创建退款申请
POST   /api/refunds/:id/transition  退款状态流转（approve/reject/cancel/complete）
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.business import (
    add_order_timeline,
    complete_refund,
    create_refund_record,
    find_order,
    restore_order_after_refund,
)
from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success, today_str

router = APIRouter()

REFUND_TRANSITIONS = {
    "pending_review": {"approve": "refunding", "reject": "rejected", "cancel": "cancelled"},
    "refunding": {"complete": "refunded"},
    "rejected": {},
    "cancelled": {},
    "refunded": {},
}


@router.get("")
def list_refunds(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    refundNo: Optional[str] = Query(default=None),
    orderNo: Optional[str] = Query(default=None),
    customerName: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    type: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.refunds,
        current=current or 1,
        pageSize=pageSize or 20,
        refundNo=refundNo,
        orderNo=orderNo,
        customerName=customerName,
        status=status,
        type=type,
    )
    return success(result)


@router.get("/stats")
def refund_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    for r in db.refunds:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    today = today_str()
    refunded = [r for r in db.refunds if r["status"] == "refunded"]
    today_refunds = [r for r in db.refunds if r["createdAt"].startswith(today)]
    paid_orders = [o for o in db.orders if o["status"] not in ("pending", "cancelled")]
    return success({
        "total": len(db.refunds),
        "pendingReview": counts.get("pending_review", 0),
        "refunding": counts.get("refunding", 0),
        "refunded": counts.get("refunded", 0),
        "rejected": counts.get("rejected", 0),
        "cancelled": counts.get("cancelled", 0),
        "todayCount": len(today_refunds),
        "refundedAmount": round(sum(r["amount"] for r in refunded), 2),
        "pendingAmount": round(sum(r["amount"] for r in db.refunds if r["status"] in ("pending_review", "refunding")), 2),
        "refundRate": round(len(refunded) / len(paid_orders) * 100, 1) if paid_orders else 0,
    })


@router.get("/{refund_id}")
def get_refund(refund_id: str, _user: dict = Depends(auth_required)):
    refund = next((r for r in db.refunds if r["id"] == refund_id), None)
    if not refund:
        return fail("退款单不存在", 404)
    return success({**refund, "order": find_order(refund.get("orderId"))})


@router.post("")
def create_refund(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    order = find_order(payload.get("orderId")) or find_order(order_no=payload.get("orderNo"))
    if not order:
        return fail("订单不存在", 404)
    if order["status"] not in ("paid", "shipped", "completed"):
        return fail("当前订单状态不支持发起退款", 400)
    refund = create_refund_record(
        order,
        amount=payload.get("amount"),
        reason=payload.get("reason") or "用户申请退款",
        rtype=payload.get("type") or "refund_only",
        operator=user.get("username", "admin"),
    )
    add_operation_log(user.get("username", "admin"), "退款管理", "创建退款单", f"退款单 {refund['refundNo']}")
    return success(refund, "退款申请创建成功")


@router.post("/{refund_id}/transition")
def transition_refund(
    refund_id: str,
    payload: Dict[str, Any] = Body(default={}),
    user: dict = Depends(auth_required),
):
    refund = next((r for r in db.refunds if r["id"] == refund_id), None)
    if not refund:
        return fail("退款单不存在", 404)
    action = payload.get("action", "")
    allowed = REFUND_TRANSITIONS.get(refund["status"], {})
    if action not in allowed:
        return fail("当前退款状态不允许执行该操作", 400)

    operator = user.get("username", "admin")
    now = now_str()
    order = find_order(refund.get("orderId"))

    if action == "approve":
        refund["status"] = "refunding"
        refund["reviewedAt"] = now
        refund["reviewer"] = operator
        refund["updatedAt"] = now
        refund.setdefault("timeline", []).append({
            "title": "审核通过", "time": now, "operator": operator,
            "description": "平台已同意退款申请，等待财务打款",
        })
        message = "已同意退款，进入退款处理"

    elif action == "reject":
        reject_reason = payload.get("rejectReason") or "不符合退款条件"
        refund["status"] = "rejected"
        refund["reviewedAt"] = now
        refund["reviewer"] = operator
        refund["rejectReason"] = reject_reason
        refund["updatedAt"] = now
        refund.setdefault("timeline", []).append({
            "title": "审核拒绝", "time": now, "operator": operator, "description": reject_reason,
        })
        if order:
            restore_order_after_refund(order, refund, reject_reason=reject_reason, operator=operator)
        message = "已拒绝退款申请"

    elif action == "cancel":
        refund["status"] = "cancelled"
        refund["updatedAt"] = now
        refund.setdefault("timeline", []).append({
            "title": "买家撤销申请", "time": now, "operator": "买家", "description": "买家主动撤销退款申请",
        })
        if order:
            restore_order_after_refund(order, refund, operator=operator)
        message = "退款申请已撤销"

    else:  # complete
        if order:
            complete_refund(order, refund, operator=operator)
        else:
            refund["status"] = "refunded"
            refund["updatedAt"] = now
            refund.setdefault("timeline", []).append({
                "title": "退款完成", "time": now, "operator": operator,
                "description": f"退款 ¥{refund['amount']} 已原路退回买家账户",
            })
        message = "退款打款完成"

    add_operation_log(operator, "退款管理", f"退款{action}", f"退款单 {refund['refundNo']}：{message}")
    return success(refund, message)
