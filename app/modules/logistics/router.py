"""
物流管理模块路由
GET    /api/logistics                 运单列表
GET    /api/logistics/stats           物流统计
GET    /api/logistics/companies       快递公司列表
GET    /api/logistics/:id             运单详情
POST   /api/logistics/:id/transition  物流状态流转
"""

import random
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.business import add_order_timeline, find_order
from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success

router = APIRouter()

EXPRESS_COMPANIES = ["顺丰速运", "京东物流", "中通快递", "圆通速递", "韵达快递"]
COMPANY_PREFIX = {"顺丰速运": "SF", "京东物流": "JD", "中通快递": "ZT", "圆通速递": "YT", "韵达快递": "YD"}

# 物流状态机
SHIPMENT_TRANSITIONS = {
    "pending_pickup": {"pickup": "picked_up", "exception": "exception"},
    "picked_up": {"transit": "in_transit", "exception": "exception"},
    "in_transit": {"deliver": "delivering", "exception": "exception"},
    "delivering": {"sign": "signed", "exception": "exception"},
    "exception": {"resume": "in_transit", "sign": "signed"},
    "signed": {},
}

ACTION_TEXT = {
    "pickup": ("已揽收", "快递员已揽收，等待发往转运中心"),
    "transit": ("运输中", "快件已到达转运中心，正在运输中"),
    "deliver": ("派送中", "快件已到达派送网点，快递员正在派送"),
    "sign": ("已签收", "快件已签收，感谢使用"),
    "exception": ("运输异常", "运输异常：请联系快递公司核实处理"),
    "resume": ("恢复运输", "异常已处理，快件恢复正常运输"),
}


@router.get("")
def list_shipments(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    logisticsNo: Optional[str] = Query(default=None),
    orderNo: Optional[str] = Query(default=None),
    company: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    receiverName: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.shipments,
        current=current or 1,
        pageSize=pageSize or 20,
        logisticsNo=logisticsNo,
        orderNo=orderNo,
        company=company,
        status=status,
        receiverName=receiverName,
    )
    return success(result)


@router.get("/stats")
def shipment_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    for s in db.shipments:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    return success({
        "total": len(db.shipments),
        "pendingPickup": counts.get("pending_pickup", 0),
        "inTransit": counts.get("picked_up", 0) + counts.get("in_transit", 0),
        "delivering": counts.get("delivering", 0),
        "signed": counts.get("signed", 0),
        "exception": counts.get("exception", 0),
        "statusCounts": counts,
    })


@router.get("/companies")
def list_companies(_user: dict = Depends(auth_required)):
    return success([
        {"name": name, "code": COMPANY_PREFIX[name]} for name in EXPRESS_COMPANIES
    ])


@router.get("/{shipment_id}")
def get_shipment(shipment_id: str, _user: dict = Depends(auth_required)):
    shipment = next((s for s in db.shipments if s["id"] == shipment_id), None)
    if not shipment:
        return fail("运单不存在", 404)
    order = find_order(shipment.get("orderId"))
    return success({**shipment, "order": order})


@router.post("/{shipment_id}/transition")
def transition_shipment(
    shipment_id: str,
    payload: Dict[str, Any] = Body(default={}),
    user: dict = Depends(auth_required),
):
    shipment = next((s for s in db.shipments if s["id"] == shipment_id), None)
    if not shipment:
        return fail("运单不存在", 404)
    action = payload.get("action", "")
    allowed = SHIPMENT_TRANSITIONS.get(shipment["status"], {})
    if action not in allowed:
        return fail("当前物流状态不允许执行该操作", 400)

    now = now_str()
    operator = user.get("username", "admin")
    shipment["status"] = allowed[action]
    title, default_desc = ACTION_TEXT[action]
    location = payload.get("location") or ("收货地址" if action == "sign" else "转运中心")
    remark = payload.get("remark")
    description = f"{default_desc}（{remark}）" if remark else default_desc
    shipment["events"].append({"time": now, "location": location, "description": description})
    shipment["updatedAt"] = now

    message = f"运单状态已更新为{title}"
    order = find_order(shipment.get("orderId"))
    if order:
        add_order_timeline(order, f"物流{title}", f"{shipment['company']} {shipment['logisticsNo']}：{description}", operator)
        if action == "sign" and order["status"] == "shipped":
            order["status"] = "completed"
            order["completedAt"] = now
            add_order_timeline(order, "确认收货", "物流已签收，订单自动完成", "系统")
            message = "已签收，关联订单自动完成"

    add_operation_log(operator, "物流管理", f"物流{title}", f"运单 {shipment['logisticsNo']}：{description}")
    return success(shipment, message)


@router.post("")
def create_shipment(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    order = find_order(payload.get("orderId")) or find_order(order_no=payload.get("orderNo"))
    if not order:
        return fail("关联订单不存在", 404)
    company = payload.get("company") or "顺丰速运"
    prefix = COMPANY_PREFIX.get(company, "EX")
    logistics_no = payload.get("logisticsNo") or f"{prefix}{random.randrange(10 ** 11, 10 ** 12)}"
    now = now_str()
    seq = max([int(s["id"]) for s in db.shipments] + [0]) + 1
    shipment = {
        "id": str(seq),
        "logisticsNo": logistics_no,
        "orderId": order["id"],
        "orderNo": order["orderNo"],
        "company": company,
        "companyCode": prefix,
        "receiverName": order.get("receiverName") or order["customerName"],
        "receiverPhone": order.get("receiverPhone") or "",
        "address": order.get("receiverAddress") or "",
        "status": "pending_pickup",
        "events": [{"time": now, "location": "商家仓库", "description": "已补录运单，等待快递揽收"}],
        "expectedAt": now,
        "createdAt": now,
        "updatedAt": now,
    }
    db.shipments.insert(0, shipment)
    add_operation_log(user.get("username", "admin"), "物流管理", "补录运单", f"运单 {logistics_no}")
    return success(shipment, "补录运单成功")
