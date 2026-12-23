"""物流运单数据（由订单派生）"""

import random
from datetime import timedelta

from .helpers import BASE, COMPANY_PREFIX, format_datetime, parse_datetime

EVENT_TEXT = {
    "picked_up": ("已揽收", "快递员已揽收，等待发往转运中心"),
    "in_transit": ("运输中", "快件已到达转运中心，正在运输中"),
    "delivering": ("派送中", "快件已到达派送网点，快递员正在派送"),
    "signed": ("已签收", "快件已签收，感谢使用"),
    "exception": ("运输异常", "运输异常：天气原因导致延误，请耐心等待"),
}


def _build_events(created, status: str) -> list:
    events = [{"time": format_datetime(created), "location": "商家仓库", "description": "商家已发货，等待快递揽收"}]
    flow = ["picked_up", "in_transit", "delivering", "signed"]
    if status == "pending_pickup":
        return events
    if status == "exception":
        steps = ["picked_up", "in_transit", "exception"]
    else:
        steps = flow[: flow.index(status) + 1]
    time = created
    for step in steps:
        time = min(BASE, time + timedelta(hours=random.randrange(2, 12)))
        _, desc = EVENT_TEXT[step]
        location = "收货地址" if step == "signed" else "转运中心"
        events.append({"time": format_datetime(time), "location": location, "description": desc})
    return events


def seed_shipments(orders: list) -> list:
    shipments = []
    seq = 0
    shipped_statuses = ["pending_pickup", "picked_up", "in_transit", "delivering", "exception", "in_transit", "delivering", "exception"]

    for order in orders:
        if order["status"] not in ("shipped", "completed") or not order["logisticsNo"]:
            continue
        seq += 1
        if order["status"] == "completed":
            status = "signed"
        else:
            status = shipped_statuses[seq % len(shipped_statuses)]
        created = parse_datetime(order["shippedAt"] or order["createdAt"])
        events = _build_events(created, status)
        shipments.append({
            "id": str(seq),
            "logisticsNo": order["logisticsNo"],
            "orderId": order["id"],
            "orderNo": order["orderNo"],
            "company": order["logisticsCompany"],
            "companyCode": COMPANY_PREFIX.get(order["logisticsCompany"], "EX"),
            "receiverName": order["receiverName"],
            "receiverPhone": order["receiverPhone"],
            "address": order["receiverAddress"],
            "status": status,
            "events": events,
            "expectedAt": format_datetime(min(BASE, created + timedelta(days=3))),
            "createdAt": format_datetime(created),
            "updatedAt": events[-1]["time"],
        })
    return shipments
