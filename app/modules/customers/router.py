"""
客户管理模块路由
GET    /api/customers
GET    /api/customers/:id
POST   /api/customers
PUT    /api/customers/:id
DELETE /api/customers/:id
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import fail, paginate, success, today_str

router = APIRouter()


@router.get("")
def list_customers(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    level: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    company: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.customers,
        current=current or 1,
        pageSize=pageSize or 20,
        name=name,
        level=level,
        source=source,
        company=company,
    )
    return success(result)


@router.get("/{customer_id}")
def get_customer(customer_id: str, _user: dict = Depends(auth_required)):
    customer = next((c for c in db.customers if c["id"] == customer_id), None)
    if not customer:
        return fail("客户不存在", 404)
    return success(customer)


@router.post("")
def create_customer(payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    new_customer = {
        "id": str(len(db.customers) + 1),
        "name": payload.get("name"),
        "company": payload.get("company"),
        "email": payload.get("email"),
        "phone": payload.get("phone"),
        "level": payload.get("level") or "normal",
        "source": payload.get("source") or "官网",
        "lastFollowUpAt": today_str(),
        "totalPurchase": 0,
        "remark": payload.get("remark") or "",
        "createdAt": today_str(),
    }
    db.customers.insert(0, new_customer)
    return success(new_customer, "新增客户成功")


@router.put("/{customer_id}")
def update_customer(customer_id: str, payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    idx = next((i for i, c in enumerate(db.customers) if c["id"] == customer_id), -1)
    if idx == -1:
        return fail("客户不存在", 404)
    db.customers[idx] = {**db.customers[idx], **payload}
    return success(db.customers[idx], "更新客户成功")


@router.delete("/{customer_id}")
def delete_customer(customer_id: str, _user: dict = Depends(auth_required)):
    idx = next((i for i, c in enumerate(db.customers) if c["id"] == customer_id), -1)
    if idx == -1:
        return fail("客户不存在", 404)
    db.customers.pop(idx)
    return success(None, "删除客户成功")
