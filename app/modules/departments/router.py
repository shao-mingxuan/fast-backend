"""
部门管理模块路由
GET    /api/system/departments        (树形)
GET    /api/system/departments/list    (平铺)
POST   /api/system/departments
PUT    /api/system/departments/:id
DELETE /api/system/departments/:id
"""

from typing import Any, Dict

from fastapi import APIRouter, Body, Depends

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import build_dept_tree, fail, success

router = APIRouter()


@router.get("")
def dept_tree(_user: dict = Depends(auth_required)):
    return success(build_dept_tree(db.departments))


@router.get("/list")
def dept_list(_user: dict = Depends(auth_required)):
    return success(db.departments)


@router.post("")
def create_dept(payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    new_dept = {
        "id": str(len(db.departments) + 1),
        "name": payload.get("name"),
        "parentId": payload.get("parentId") or None,
        "leader": payload.get("leader"),
        "sort": payload.get("sort") or 1,
        "status": payload.get("status") or "active",
    }
    db.departments.append(new_dept)
    return success(new_dept, "新增部门成功")


@router.put("/{dept_id}")
def update_dept(dept_id: str, payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    idx = next((i for i, d in enumerate(db.departments) if d["id"] == dept_id), -1)
    if idx == -1:
        return fail("部门不存在", 404)
    db.departments[idx] = {**db.departments[idx], **payload}
    return success(db.departments[idx], "更新部门成功")


@router.delete("/{dept_id}")
def delete_dept(dept_id: str, _user: dict = Depends(auth_required)):
    idx = next((i for i, d in enumerate(db.departments) if d["id"] == dept_id), -1)
    if idx == -1:
        return fail("部门不存在", 404)
    if any(d["parentId"] == dept_id for d in db.departments):
        return fail("存在子部门，不可删除", 400)
    db.departments.pop(idx)
    return success(None, "删除部门成功")
