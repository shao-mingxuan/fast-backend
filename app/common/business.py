"""
跨模块业务辅助：订单/支付/退款/物流之间的状态联动
"""

import random
from typing import Optional

from app.common.db import db
from app.common.utils import add_operation_log, now_str, today_str

METHOD_NAMES = {"wechat": "微信支付", "alipay": "支付宝", "unionpay": "银联支付", "balance": "余额支付"}
METHOD_PREFIX = {"wechat": "WX", "alipay": "ALI", "unionpay": "UP", "balance": "BAL"}


def find_order(order_id: Optional[str] = None, order_no: Optional[str] = None) -> Optional[dict]:
    if order_id:
        order = next((o for o in db.orders if o["id"] == str(order_id)), None)
        if order:
            return order
    if order_no:
        return next((o for o in db.orders if o["orderNo"] == order_no), None)
    return None


def add_order_timeline(order: dict, title: str, description: str = "", operator: str = "系统") -> None:
    t = now_str()
    order.setdefault("timeline", []).append({
        "title": title,
        "time": t,
        "operator": operator,
        "description": description,
    })
    order["updatedAt"] = t


def find_payment_by_order(order_id: str) -> Optional[dict]:
    return next((p for p in db.payments if p["orderId"] == str(order_id)), None)


def create_payment_for_order(order: dict, status: str = "pending") -> dict:
    """为订单创建支付流水（pending / success）"""
    seq = max([int(p["id"]) for p in db.payments] + [0]) + 1
    now = now_str()
    channel = order.get("paymentMethod") or "wechat"
    payment = {
        "id": str(seq),
        "paymentNo": f"PAY{now[:10].replace('-', '')}{seq:05d}",
        "orderId": order["id"],
        "orderNo": order["orderNo"],
        "customerName": order.get("customerName") or "散客",
        "amount": order.get("totalAmount", 0),
        "channel": channel,
        "channelName": METHOD_NAMES.get(channel, "微信支付"),
        "status": status,
        "tradeNo": f"{METHOD_PREFIX.get(channel, 'PAY')}{random.randrange(10 ** 15, 10 ** 16)}" if status == "success" else "",
        "paidAt": now if status == "success" else None,
        "remark": "订单支付" if status in ("pending", "success") else "",
        "createdAt": now,
        "updatedAt": now,
    }
    db.payments.insert(0, payment)
    return payment


def _find_member(order: dict) -> Optional[dict]:
    customer_id = order.get("customerId")
    if customer_id:
        member = next((m for m in db.customers if m["id"] == str(customer_id)), None)
        if member:
            return member
    name = order.get("customerName") or ""
    return next((m for m in db.customers if m["name"] == name), None)


def _find_product(item: dict) -> Optional[dict]:
    pid = item.get("productId")
    if pid:
        product = next((p for p in db.products if p["id"] == str(pid)), None)
        if product:
            return product
    sku = item.get("sku")
    if sku:
        return next((p for p in db.products if p["sku"] == sku), None)
    return None


def _sync_member_level(member: dict):
    """根据成长值重新计算会员等级，返回 (旧等级名, 新等级名) 或 None"""
    active_levels = [lv for lv in db.member_levels if lv.get("status", "active") == "active"]
    growth = int(member.get("growth", 0))
    eligible = [lv for lv in active_levels if growth >= lv.get("minGrowth", 0)]
    target = max(eligible, key=lambda lv: lv.get("rank", 0)) if eligible else None
    old_code = member.get("memberLevel") or "normal"
    if not target or target["code"] == old_code:
        return None
    old_name = next((lv["name"] for lv in db.member_levels if lv["code"] == old_code), old_code)
    member["memberLevel"] = target["code"]
    member["level"] = target["code"]
    return old_name, target["name"]


def apply_order_benefits(order: dict) -> list:
    """
    订单支付成功后的一次性权益写入：
    - 扣减商品库存、累计销量
    - 累计会员成长值 / 积分 / 订单数 / 消费额，并按成长值自动升降级
    - 核销订单使用的优惠券
    """
    if order.get("benefitsApplied"):
        return []
    notes = []

    if not order.get("stockDeducted"):
        low_stock_names = []
        for item in order.get("items", []):
            product = _find_product(item)
            if not product:
                continue
            qty = int(item.get("quantity") or 0)
            if qty <= 0:
                continue
            before = product.get("stock", 0)
            product["stock"] = max(0, before - qty)
            product["sales"] = product.get("sales", 0) + qty
            product["updatedAt"] = now_str()
            if before < qty:
                low_stock_names.append(product["name"])
        order["stockDeducted"] = True
        notes.append("已扣减商品库存并累计销量")
        if low_stock_names:
            notes.append(f"库存预警：{'、'.join(low_stock_names[:3])} 库存不足")

    member = _find_member(order)
    if member:
        amount = float(order.get("totalAmount") or 0)
        growth_add = int(round(amount))
        points_add = max(1, growth_add // 10) if growth_add > 0 else 0
        member["growth"] = int(member.get("growth", 0)) + growth_add
        member["points"] = int(member.get("points", 0)) + points_add
        member["orderCount"] = int(member.get("orderCount", 0)) + 1
        member["totalPurchase"] = round(float(member.get("totalPurchase", 0)) + amount, 2)
        member["lastOrderAt"] = today_str()
        level_change = _sync_member_level(member)
        notes.append(f"会员成长值 +{growth_add}、积分 +{points_add}")
        if level_change:
            old_name, new_name = level_change
            notes.append(f"会员等级由 {old_name} 升级为 {new_name}")
            add_order_timeline(order, "会员升级", f"{member['name']} 等级由 {old_name} 升级为 {new_name}", "系统")
            add_operation_log("系统", "会员管理", "自动升级", f"会员「{member['name']}」{old_name} → {new_name}")

    if order.get("couponId") and not order.get("couponRedeemed"):
        coupon = next((c for c in db.coupons if c["id"] == str(order["couponId"])), None)
        if coupon:
            coupon["used"] = min(coupon.get("total", 0), coupon.get("used", 0) + 1)
            order["couponRedeemed"] = True
            notes.append(f"优惠券「{coupon['name']}」已核销")

    order["benefitsApplied"] = True
    if notes:
        add_order_timeline(order, "交易联动", "；".join(notes), "系统")
    return notes


def reverse_order_benefits(order: dict) -> list:
    """
    订单退款完成后的权益回退：
    - 回补商品库存、扣减销量
    - 回退会员成长值 / 积分 / 订单数 / 消费额，并重新计算等级
    - 退回已核销优惠券
    """
    if not order.get("benefitsApplied"):
        return []
    notes = []

    if order.get("stockDeducted"):
        for item in order.get("items", []):
            product = _find_product(item)
            if not product:
                continue
            qty = int(item.get("quantity") or 0)
            if qty <= 0:
                continue
            product["stock"] = product.get("stock", 0) + qty
            product["sales"] = max(0, product.get("sales", 0) - qty)
            product["updatedAt"] = now_str()
        order["stockDeducted"] = False
        notes.append("已回补商品库存并扣减销量")

    member = _find_member(order)
    if member:
        amount = float(order.get("totalAmount") or 0)
        growth_sub = int(round(amount))
        points_sub = max(1, growth_sub // 10) if growth_sub > 0 else 0
        member["growth"] = max(0, int(member.get("growth", 0)) - growth_sub)
        member["points"] = max(0, int(member.get("points", 0)) - points_sub)
        member["orderCount"] = max(0, int(member.get("orderCount", 0)) - 1)
        member["totalPurchase"] = max(0, round(float(member.get("totalPurchase", 0)) - amount, 2))
        level_change = _sync_member_level(member)
        notes.append(f"已回退会员成长值 -{growth_sub}、积分 -{points_sub}")
        if level_change:
            old_name, new_name = level_change
            notes.append(f"会员等级调整为 {new_name}")
            add_operation_log("系统", "会员管理", "等级重算", f"会员「{member['name']}」{old_name} → {new_name}")

    if order.get("couponId") and order.get("couponRedeemed"):
        coupon = next((c for c in db.coupons if c["id"] == str(order["couponId"])), None)
        if coupon:
            coupon["used"] = max(0, coupon.get("used", 0) - 1)
        order["couponRedeemed"] = False
        notes.append("订单使用的优惠券已退回")

    order["benefitsApplied"] = False
    if notes:
        add_order_timeline(order, "退款联动", "；".join(notes), "系统")
    return notes


def mark_order_paid(order: dict, operator: str = "系统", remark: str = "确认收款成功") -> list:
    """将订单置为已付款，同步支付流水，并写入库存、会员、优惠券联动"""
    order["status"] = "paid"
    order["payStatus"] = "paid"
    order["paidAt"] = now_str()
    add_order_timeline(order, "支付成功", remark, operator)
    payment = find_payment_by_order(order["id"])
    prefix = METHOD_PREFIX.get(order.get("paymentMethod", ""), "PAY")
    if payment:
        payment["status"] = "success"
        payment["paidAt"] = order["paidAt"]
        payment["updatedAt"] = order["paidAt"]
        if not payment.get("tradeNo"):
            payment["tradeNo"] = f"{prefix}{random.randrange(10 ** 15, 10 ** 16)}"
    else:
        payment = create_payment_for_order(order, "success")
        payment["paidAt"] = order["paidAt"]
        payment["tradeNo"] = f"{prefix}{random.randrange(10 ** 15, 10 ** 16)}"
    return apply_order_benefits(order)


def create_refund_record(
    order: dict,
    amount: Optional[float] = None,
    reason: str = "",
    rtype: str = "refund_only",
    operator: str = "买家",
    auto_complete: bool = False,
) -> dict:
    """创建退款单，并同步订单退款状态"""
    seq = max([int(r["id"]) for r in db.refunds] + [0]) + 1
    now = now_str()
    refund_amount = round(float(amount), 2) if amount is not None else order["totalAmount"]
    refund_amount = min(refund_amount, order["totalAmount"])
    timeline = [{
        "title": "提交退款申请",
        "time": now,
        "operator": operator,
        "description": f"{operator}申请{'仅退款' if rtype == 'refund_only' else '退货退款'}，金额 ¥{refund_amount}",
    }]
    refund = {
        "id": str(seq),
        "refundNo": f"RF{now[:10].replace('-', '')}{seq:04d}",
        "orderId": order["id"],
        "orderNo": order["orderNo"],
        "customerName": order["customerName"],
        "memberLevel": order.get("memberLevel"),
        "amount": refund_amount,
        "type": rtype,
        "reason": reason or "用户申请退款",
        "status": "refunded" if auto_complete else "pending_review",
        "evidence": "",
        "reviewedAt": now if auto_complete else None,
        "reviewer": operator if auto_complete else None,
        "rejectReason": None,
        "timeline": timeline,
        "createdAt": now,
        "updatedAt": now,
    }
    if auto_complete:
        timeline.append({"title": "退款完成", "time": now, "operator": operator, "description": f"退款 ¥{refund_amount} 已原路退回"})
    db.refunds.insert(0, refund)
    if order["status"] not in ("refunding", "refunded"):
        order["refundFrom"] = order["status"]
    order["status"] = "refunded" if auto_complete else "refunding"
    order["refundStatus"] = "refunded" if auto_complete else "applying"
    add_order_timeline(order, "申请退款", f"退款金额 ¥{refund_amount}，退款原因：{refund['reason']}", operator)
    if auto_complete:
        reverse_order_benefits(order)
    return refund


def complete_refund(order: dict, refund: dict, operator: str = "admin") -> None:
    """退款打款完成：同步订单、支付流水，并回退库存、会员成长值、优惠券"""
    now = now_str()
    refund["status"] = "refunded"
    refund["updatedAt"] = now
    refund.setdefault("timeline", []).append({
        "title": "退款完成",
        "time": now,
        "operator": operator,
        "description": f"退款 ¥{refund['amount']} 已原路退回买家账户",
    })
    order["status"] = "refunded"
    order["refundStatus"] = "refunded"
    add_order_timeline(order, "退款完成", f"退款 ¥{refund['amount']} 已原路退回", operator)
    payment = find_payment_by_order(order["id"])
    if payment:
        payment["status"] = "refunded"
        payment["updatedAt"] = now
    reverse_order_benefits(order)


def restore_order_after_refund(order: dict, refund: dict, reject_reason: str = "", operator: str = "admin") -> None:
    """拒绝/撤销退款：恢复订单到申请前状态"""
    now = now_str()
    restore_status = order.get("refundFrom") or "paid"
    order["status"] = restore_status
    order["refundStatus"] = "rejected" if refund["status"] == "rejected" else "cancelled"
    refund["updatedAt"] = now
    if reject_reason:
        add_order_timeline(order, "退款被拒绝", reject_reason, operator)
        add_operation_log(operator, "退款管理", "拒绝退款", f"退款单 {refund['refundNo']}：{reject_reason}")
    else:
        add_order_timeline(order, "退款已撤销", "买家撤销退款申请，订单恢复正常", operator)
