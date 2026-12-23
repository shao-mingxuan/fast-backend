"""
支付管理模块路由
GET    /api/payments                 支付流水列表
GET    /api/payments/stats           支付统计
GET    /api/payments/:id             支付详情
POST   /api/payments/:id/transition  支付状态流转（confirm/fail/close/refund/retry）
"""

import random
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.business import (
    METHOD_NAMES,
    add_order_timeline,
    create_refund_record,
    find_order,
    find_payment_by_order,
    mark_order_paid,
    reverse_order_benefits,
)
from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success, today_str

router = APIRouter()

PAYMENT_TRANSITIONS = {
    "pending": {"confirm": "success", "fail": "failed", "close": "closed"},
    "failed": {"retry": "pending"},
    "success": {"refund": "refunded"},
    "closed": {},
    "refunded": {},
}

CHANNEL_PREFIX = {"wechat": "WX", "alipay": "ALI", "unionpay": "UP", "balance": "BAL"}


@router.get("")
def list_payments(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    paymentNo: Optional[str] = Query(default=None),
    orderNo: Optional[str] = Query(default=None),
    customerName: Optional[str] = Query(default=None),
    channel: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.payments,
        current=current or 1,
        pageSize=pageSize or 20,
        paymentNo=paymentNo,
        orderNo=orderNo,
        customerName=customerName,
        channel=channel,
        status=status,
    )
    return success(result)


@router.get("/stats")
def payment_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    channel_map: Dict[str, int] = {}
    channel_amount: Dict[str, float] = {}
    for p in db.payments:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
        if p["status"] in ("success", "refunded"):
            channel_map[p["channel"]] = channel_map.get(p["channel"], 0) + 1
            channel_amount[p["channel"]] = round(channel_amount.get(p["channel"], 0) + p["amount"], 2)
    today = today_str()
    success_payments = [p for p in db.payments if p["status"] in ("success", "refunded")]
    today_payments = [p for p in success_payments if (p.get("paidAt") or "").startswith(today)]
    total_success = len(success_payments)
    success_rate = round(total_success / len(db.payments) * 100, 1) if db.payments else 0
    return success({
        "totalCount": len(db.payments),
        "successCount": total_success,
        "successAmount": round(sum(p["amount"] for p in success_payments), 2),
        "todayAmount": round(sum(p["amount"] for p in today_payments), 2),
        "todayCount": len(today_payments),
        "successRate": success_rate,
        "pendingCount": counts.get("pending", 0),
        "failedCount": counts.get("failed", 0),
        "refundedAmount": round(sum(p["amount"] for p in db.payments if p["status"] == "refunded"), 2),
        "statusCounts": counts,
        "channelStats": [
            {
                "key": key,
                "name": METHOD_NAMES.get(key, key),
                "count": channel_map.get(key, 0),
                "amount": channel_amount.get(key, 0),
            }
            for key in ("wechat", "alipay", "unionpay", "balance")
        ],
    })


@router.get("/{payment_id}")
def get_payment(payment_id: str, _user: dict = Depends(auth_required)):
    payment = next((p for p in db.payments if p["id"] == payment_id), None)
    if not payment:
        return fail("支付流水不存在", 404)
    return success({**payment, "order": find_order(payment.get("orderId"))})


@router.post("/{payment_id}/transition")
def transition_payment(
    payment_id: str,
    payload: Dict[str, Any] = Body(default={}),
    user: dict = Depends(auth_required),
):
    payment = next((p for p in db.payments if p["id"] == payment_id), None)
    if not payment:
        return fail("支付流水不存在", 404)
    action = payload.get("action", "")
    allowed = PAYMENT_TRANSITIONS.get(payment["status"], {})
    if action not in allowed:
        return fail("当前支付状态不允许执行该操作", 400)

    operator = user.get("username", "admin")
    now = now_str()
    order = find_order(payment.get("orderId"))

    if action == "confirm":
        if order and order["status"] != "pending":
            return fail("关联订单已取消或状态已变更，无法确认收款", 400)
        payment["status"] = "success"
        payment["paidAt"] = now
        payment["updatedAt"] = now
        if not payment.get("tradeNo"):
            payment["tradeNo"] = f"{CHANNEL_PREFIX.get(payment['channel'], 'PAY')}{random.randrange(10 ** 15, 10 ** 16)}"
        if order:
            mark_order_paid(order, operator, "支付流水确认收款成功")
        message = "已确认收款"

    elif action == "fail":
        payment["status"] = "failed"
        payment["remark"] = payload.get("remark") or "支付失败"
        payment["updatedAt"] = now
        message = "已标记为支付失败"

    elif action == "close":
        payment["status"] = "closed"
        payment["updatedAt"] = now
        if order and order["status"] == "pending":
            order["status"] = "cancelled"
            order["payStatus"] = "closed"
            order["cancelledAt"] = now
            add_order_timeline(order, "关闭交易", "支付流水已关闭，订单取消", operator)
        message = "交易已关闭"

    elif action == "retry":
        if order and order["status"] != "pending":
            return fail("关联订单状态已变更，无法重新发起支付", 400)
        payment["status"] = "pending"
        payment["remark"] = payload.get("remark") or "重新发起支付"
        payment["updatedAt"] = now
        message = "已重新发起支付"

    else:  # refund
        payment["status"] = "refunded"
        payment["updatedAt"] = now
        if order and order["status"] != "refunded":
            existing = next(
                (r for r in db.refunds if r["orderId"] == order["id"] and r["status"] in ("pending_review", "refunding")),
                None,
            )
            if existing:
                existing["status"] = "refunded"
                existing["updatedAt"] = now
                existing.setdefault("timeline", []).append({
                    "title": "退款完成", "time": now, "operator": operator,
                    "description": f"退款 ¥{existing['amount']} 已原路退回买家账户",
                })
                order["status"] = "refunded"
                order["refundStatus"] = "refunded"
                add_order_timeline(order, "退款完成", f"退款 ¥{existing['amount']} 已原路退回", operator)
            else:
                create_refund_record(order, amount=payment["amount"], reason="支付流水退款",
                                     operator=operator, auto_complete=True)
            reverse_order_benefits(order)
        message = "退款完成"

    add_operation_log(operator, "支付管理", f"支付流水{action}", f"支付单 {payment['paymentNo']}：{message}")
    return success(payment, message)


@router.post("")
def create_payment(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    order = find_order(payload.get("orderId")) or find_order(order_no=payload.get("orderNo"))
    if not order:
        return fail("关联订单不存在", 404)
    if find_payment_by_order(order["id"]):
        return fail("该订单已存在支付流水", 400)
    seq = max([int(p["id"]) for p in db.payments] + [0]) + 1
    now = now_str()
    payment = {
        "id": str(seq),
        "paymentNo": f"PAY{now[:10].replace('-', '')}{seq:05d}",
        "orderId": order["id"],
        "orderNo": order["orderNo"],
        "customerName": order["customerName"],
        "amount": payload.get("amount") or order["totalAmount"],
        "channel": payload.get("channel") or order.get("paymentMethod") or "wechat",
        "channelName": METHOD_NAMES.get(payload.get("channel") or "wechat", "微信支付"),
        "status": "pending",
        "tradeNo": "",
        "paidAt": None,
        "remark": "",
        "createdAt": now,
        "updatedAt": now,
    }
    db.payments.insert(0, payment)
    add_operation_log(user.get("username", "admin"), "支付管理", "新增支付流水", f"支付单 {payment['paymentNo']}")
    return success(payment, "新增支付流水成功")
