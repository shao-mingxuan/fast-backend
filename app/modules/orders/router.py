"""
订单管理模块路由
GET    /api/orders              订单列表
GET    /api/orders/stats        订单状态统计
GET    /api/orders/:id          订单详情（含物流、退款单）
POST   /api/orders              新增订单
PUT    /api/orders/:id          编辑订单
DELETE /api/orders/:id          删除订单
POST   /api/orders/:id/transition  订单状态流转（pay/cancel/ship/confirm/refund）
"""

import random
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.business import (
    METHOD_NAMES,
    add_order_timeline,
    create_payment_for_order,
    create_refund_record,
    find_order,
    find_payment_by_order,
    mark_order_paid,
)
from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success, today_str

router = APIRouter()

# 订单状态机：当前状态 -> {动作: 目标状态}
ORDER_TRANSITIONS = {
    "pending": {"pay": "paid", "cancel": "cancelled"},
    "paid": {"ship": "shipped", "refund": "refunding"},
    "shipped": {"confirm": "completed", "refund": "refunding"},
    "completed": {"refund": "refunding"},
}


def _with_relations(order: dict) -> dict:
    shipment = next((s for s in db.shipments if s["orderId"] == order["id"]), None)
    refunds = [r for r in db.refunds if r["orderId"] == order["id"]]
    return {**order, "shipment": shipment, "refunds": refunds}


@router.get("")
def list_orders(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    orderNo: Optional[str] = Query(default=None),
    customerName: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    paymentMethod: Optional[str] = Query(default=None),
    channel: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    items = db.orders
    if keyword:
        items = [
            o for o in items
            if keyword.lower() in o["orderNo"].lower()
            or keyword in o["customerName"]
            or keyword in (o.get("receiverPhone") or "")
        ]
    result = paginate(
        items,
        current=current or 1,
        pageSize=pageSize or 20,
        orderNo=orderNo,
        customerName=customerName,
        status=status,
        paymentMethod=paymentMethod,
        channel=channel,
    )
    return success(result)


@router.get("/stats")
def order_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    for o in db.orders:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    today = today_str()
    valid_orders = [o for o in db.orders if o["status"] != "cancelled"]
    total_amount = round(sum(o["totalAmount"] for o in valid_orders), 2)
    today_orders = [o for o in db.orders if o["createdAt"].startswith(today)]
    pending_refunds = [r for r in db.refunds if r["status"] in ("pending_review", "refunding")]
    return success({
        "total": len(db.orders),
        "statusCounts": counts,
        "pendingShip": counts.get("paid", 0),
        "pendingRefund": len(pending_refunds),
        "todayOrders": len(today_orders),
        "todayAmount": round(sum(o["totalAmount"] for o in today_orders if o["status"] != "cancelled"), 2),
        "totalAmount": total_amount,
        "avgAmount": round(total_amount / len(valid_orders), 2) if valid_orders else 0,
        "refunding": counts.get("refunding", 0) + counts.get("refunded", 0),
    })


@router.get("/{order_id}")
def get_order(order_id: str, _user: dict = Depends(auth_required)):
    order = find_order(order_id)
    if not order:
        return fail("订单不存在", 404)
    return success(_with_relations(order))


@router.post("")
def create_order(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    customer = None
    if payload.get("customerId"):
        customer = next((c for c in db.customers if c["id"] == str(payload.get("customerId"))), None)

    # 解析商品明细，优先按商品 ID / SKU 从商品库取值
    items = []
    for raw in payload.get("items") or []:
        product = None
        if raw.get("productId"):
            product = next((p for p in db.products if p["id"] == str(raw["productId"])), None)
        if not product and raw.get("sku"):
            product = next((p for p in db.products if p["sku"] == raw["sku"]), None)
        if product:
            if product.get("status") != "on_sale":
                return fail(f"商品「{product['name']}」未上架，无法下单", 400)
            quantity = int(raw.get("quantity") or 1)
            if quantity <= 0:
                return fail("商品数量必须大于 0", 400)
            items.append({
                "productId": product["id"],
                "productName": product["name"],
                "sku": product["sku"],
                "spec": raw.get("spec") or product.get("categoryName") or "默认规格",
                "price": float(product["price"]),
                "quantity": quantity,
            })
        elif raw.get("productName"):
            items.append({
                "productId": raw.get("productId") or "",
                "productName": raw["productName"],
                "sku": raw.get("sku") or "",
                "spec": raw.get("spec") or "默认规格",
                "price": float(raw.get("price") or 0),
                "quantity": int(raw.get("quantity") or 1),
            })

    if items:
        product_amount = round(sum(float(it["price"]) * int(it["quantity"]) for it in items), 2)
    else:
        product_amount = round(float(payload.get("productAmount") or payload.get("totalAmount") or 0), 2)

    # 会员折扣
    member_level_code = customer["memberLevel"] if customer else (payload.get("memberLevel") or "normal")
    level = next((lv for lv in db.member_levels if lv["code"] == member_level_code), None)
    discount_percent = level["discount"] if level else 100
    member_discount = round(product_amount * (100 - discount_percent) / 100, 2) if discount_percent < 100 else 0

    # 运费：满 99 包邮
    freight = float(payload.get("freight")) if payload.get("freight") is not None else (0 if product_amount >= 99 else 8)

    # 优惠券校验与计算
    coupon = None
    coupon_discount = 0.0
    coupon_ref = payload.get("couponId") or payload.get("couponCode")
    if coupon_ref:
        coupon = next((c for c in db.coupons if c["id"] == str(coupon_ref) or c["code"] == str(coupon_ref)), None)
        if not coupon:
            return fail("优惠券不存在", 400)
        if coupon.get("status") != "active":
            return fail("优惠券未生效或已失效", 400)
        if coupon.get("used", 0) >= coupon.get("total", 0):
            return fail("优惠券已被使用完", 400)
        threshold = float(coupon.get("threshold") or 0)
        if product_amount < threshold:
            return fail(f"订单金额未达到优惠券使用门槛 ¥{threshold:g}", 400)
        ctype = coupon.get("type")
        if ctype == "full_reduction":
            coupon_discount = min(float(coupon.get("amount") or 0), product_amount)
        elif ctype == "discount":
            cpercent = int(coupon.get("discount") or 100)
            coupon_discount = round(product_amount * (100 - cpercent) / 100, 2)
        elif ctype == "free_shipping":
            freight = 0

    discount_amount = round(member_discount + coupon_discount, 2)
    total_amount = round(max(0.01, product_amount + freight - discount_amount), 2)

    seq = max([int(o["id"]) for o in db.orders] + [0]) + 1
    now = now_str()
    payment_method = payload.get("paymentMethod") or "wechat"
    customer_name = customer["name"] if customer else (payload.get("customerName") or "散客")
    receiver_name = payload.get("receiverName") or customer_name
    receiver_phone = payload.get("receiverPhone") or (customer["phone"] if customer else "")
    receiver_address = payload.get("receiverAddress") or (customer.get("company") and f"{customer.get('company')} 收货地址" or "待补充收货地址")

    new_order = {
        "id": str(seq),
        "orderNo": f"ORD{datetime.now().strftime('%Y%m%d')}{seq:04d}",
        "customerId": customer["id"] if customer else (payload.get("customerId") or ""),
        "customerName": customer_name,
        "memberLevel": member_level_code,
        "channel": payload.get("channel") or "网页",
        "items": items,
        "productAmount": product_amount,
        "freight": round(freight, 2),
        "discountAmount": discount_amount,
        "totalAmount": total_amount,
        "productCount": sum(int(it["quantity"]) for it in items) or int(payload.get("productCount") or 1),
        "status": "pending",
        "payStatus": "unpaid",
        "shipStatus": "unshipped",
        "refundStatus": "none",
        "refundFrom": "",
        "paymentMethod": payment_method,
        "couponId": coupon["id"] if coupon else "",
        "couponName": coupon["name"] if coupon else "",
        "couponCode": coupon["code"] if coupon else "",
        "couponDiscount": round(coupon_discount, 2),
        "couponRedeemed": False,
        "stockDeducted": False,
        "benefitsApplied": False,
        "receiverName": receiver_name,
        "receiverPhone": receiver_phone,
        "receiverAddress": receiver_address,
        "logisticsCompany": "",
        "logisticsNo": "",
        "remark": payload.get("remark") or "",
        "timeline": [{
            "title": "提交订单",
            "time": now,
            "operator": "买家",
            "description": f"订单创建成功，实付 ¥{total_amount}，等待支付",
        }],
        "paidAt": None, "shippedAt": None, "completedAt": None, "cancelledAt": None,
        "createdAt": now,
        "updatedAt": now,
    }
    db.orders.insert(0, new_order)
    create_payment_for_order(new_order, "pending")
    detail = f"订单号 {new_order['orderNo']}，金额 ¥{total_amount}"
    if coupon:
        detail += f"，使用优惠券「{coupon['name']}」"
    add_operation_log(user.get("username", "admin"), "订单管理", "新增订单", detail)
    return success(new_order, "新增订单成功，已生成待支付流水")


@router.put("/{order_id}")
def update_order(order_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    order = find_order(order_id)
    if not order:
        return fail("订单不存在", 404)
    protected = {"id", "orderNo", "timeline", "status"}
    for key, value in payload.items():
        if key not in protected:
            order[key] = value
    order["updatedAt"] = now_str()
    add_operation_log(user.get("username", "admin"), "订单管理", "编辑订单", f"订单号 {order['orderNo']}")
    return success(order, "更新订单成功")


@router.delete("/{order_id}")
def delete_order(order_id: str, user: dict = Depends(auth_required)):
    order = find_order(order_id)
    if not order:
        return fail("订单不存在", 404)
    db.orders.remove(order)
    add_operation_log(user.get("username", "admin"), "订单管理", "删除订单", f"订单号 {order['orderNo']}")
    return success(None, "删除订单成功")


@router.post("/{order_id}/transition")
def transition_order(
    order_id: str,
    payload: Dict[str, Any] = Body(default={}),
    user: dict = Depends(auth_required),
):
    order = find_order(order_id)
    if not order:
        return fail("订单不存在", 404)
    action = payload.get("action", "")
    allowed = ORDER_TRANSITIONS.get(order["status"], {})
    if action not in allowed:
        return fail("当前订单状态不允许执行该操作", 400)

    operator = user.get("username", "admin")
    now = now_str()

    if action == "pay":
        mark_order_paid(order, operator, "运营确认收款成功")
        message = "确认收款成功，订单已进入待发货"

    elif action == "cancel":
        order["status"] = "cancelled"
        order["payStatus"] = "closed"
        order["cancelledAt"] = now
        # 同步关闭待支付/失败的支付流水，避免取消后仍可确认收款
        payment = find_payment_by_order(order["id"])
        if payment and payment["status"] in ("pending", "failed"):
            payment["status"] = "closed"
            payment["updatedAt"] = now
            payment["remark"] = "订单已取消，支付关闭"
        add_order_timeline(order, "取消订单", payload.get("remark") or "运营取消订单", operator)
        message = "订单已取消，支付流水已同步关闭"

    elif action == "ship":
        company = payload.get("logisticsCompany") or "顺丰速运"
        prefix = {"顺丰速运": "SF", "京东物流": "JD", "中通快递": "ZT", "圆通速递": "YT", "韵达快递": "YD"}.get(company, "EX")
        logistics_no = payload.get("logisticsNo") or f"{prefix}{random.randrange(10 ** 11, 10 ** 12)}"
        order["status"] = "shipped"
        order["shipStatus"] = "shipped"
        order["logisticsCompany"] = company
        order["logisticsNo"] = logistics_no
        order["shippedAt"] = now
        add_order_timeline(order, "商品发货", f"{company} 已发货，运单号 {logistics_no}", operator)
        ship_id = max([int(s["id"]) for s in db.shipments] + [0]) + 1
        db.shipments.insert(0, {
            "id": str(ship_id),
            "logisticsNo": logistics_no,
            "orderId": order["id"],
            "orderNo": order["orderNo"],
            "company": company,
            "companyCode": prefix,
            "receiverName": order.get("receiverName") or order["customerName"],
            "receiverPhone": order.get("receiverPhone") or "",
            "address": order.get("receiverAddress") or "",
            "status": "pending_pickup",
            "events": [{"time": now, "location": "商家仓库", "description": "商家已发货，等待快递揽收"}],
            "expectedAt": now,
            "createdAt": now,
            "updatedAt": now,
        })
        message = "发货成功，已生成物流运单"

    elif action == "confirm":
        order["status"] = "completed"
        order["completedAt"] = now
        add_order_timeline(order, "确认收货", "买家已确认收货，订单完成", operator)
        shipment = next((s for s in db.shipments if s["orderId"] == order["id"]), None)
        if shipment and shipment["status"] != "signed":
            shipment["status"] = "signed"
            shipment["updatedAt"] = now
            shipment.setdefault("events", []).append({
                "time": now, "location": "收货地址", "description": "快件已签收，感谢使用",
            })
        message = "订单已完成"

    else:  # refund
        refund = create_refund_record(
            order,
            amount=payload.get("amount"),
            reason=payload.get("reason") or "用户申请退款",
            rtype=payload.get("refundType") or "refund_only",
            operator=operator,
        )
        message = f"已创建退款单 {refund['refundNo']}，等待审核"

    add_operation_log(operator, "订单管理", f"订单{action}", f"订单号 {order['orderNo']}：{message}")
    return success(_with_relations(order), message)
