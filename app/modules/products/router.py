"""
商品管理模块路由
GET    /api/products                商品列表
GET    /api/products/stats          商品统计
GET    /api/products/categories     商品分类列表
POST   /api/products/categories     新增分类
PUT    /api/products/categories/:id 编辑分类
DELETE /api/products/categories/:id 删除分类
GET    /api/products/:id            商品详情
POST   /api/products                新增商品
PUT    /api/products/:id            编辑商品
DELETE /api/products/:id            删除商品
POST   /api/products/:id/transition 上下架
POST   /api/products/:id/stock      库存调整
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success

router = APIRouter()


def _category_name(category_id: Optional[str]) -> str:
    cat = next((c for c in db.product_categories if c["id"] == str(category_id)), None)
    if not cat:
        return ""
    parent = next((c for c in db.product_categories if c["id"] == cat["parentId"]), None)
    return f"{parent['name']} / {cat['name']}" if parent else cat["name"]


def _refresh_category_counts() -> None:
    for cat in db.product_categories:
        child_ids = {c["id"] for c in db.product_categories if c["parentId"] == cat["id"]}
        target_ids = child_ids | {cat["id"]}
        cat["productCount"] = sum(1 for p in db.products if p["categoryId"] in target_ids)


@router.get("")
def list_products(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    categoryId: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    items = db.products
    if categoryId:
        # 选择父分类时包含其子分类商品
        child_ids = [c["id"] for c in db.product_categories if c["parentId"] == str(categoryId)] + [str(categoryId)]
        items = [p for p in items if p["categoryId"] in child_ids]
    result = paginate(
        items,
        current=current or 1,
        pageSize=pageSize or 20,
        name=name,
        status=status,
        brand=brand,
    )
    return success(result)


@router.get("/stats")
def product_stats(_user: dict = Depends(auth_required)):
    counts: Dict[str, int] = {}
    for p in db.products:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    low_stock = [p for p in db.products if p["stock"] <= p.get("warningStock", 20)]
    return success({
        "total": len(db.products),
        "onSale": counts.get("on_sale", 0),
        "offShelf": counts.get("off_shelf", 0),
        "draft": counts.get("draft", 0),
        "lowStock": len(low_stock),
        "totalStock": sum(p["stock"] for p in db.products),
        "stockValue": round(sum(p["stock"] * p["costPrice"] for p in db.products), 2),
        "totalSales": sum(p["sales"] for p in db.products),
        "categories": len([c for c in db.product_categories if not c["parentId"]]),
    })


# ======================== 分类 ========================

@router.get("/categories")
def list_categories(_user: dict = Depends(auth_required)):
    _refresh_category_counts()
    return success(db.product_categories)


@router.post("/categories")
def create_category(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    if not payload.get("name"):
        return fail("请输入分类名称", 400)
    cat_id = str(max([int(c["id"]) for c in db.product_categories] + [0]) + 1)
    cat = {
        "id": cat_id,
        "name": payload["name"],
        "parentId": payload.get("parentId") or None,
        "sort": int(payload.get("sort") or 1),
        "status": payload.get("status") or "active",
    }
    db.product_categories.append(cat)
    add_operation_log(user.get("username", "admin"), "商品管理", "新增分类", f"分类「{cat['name']}」")
    return success(cat, "新增分类成功")


@router.put("/categories/{category_id}")
def update_category(category_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    cat = next((c for c in db.product_categories if c["id"] == category_id), None)
    if not cat:
        return fail("分类不存在", 404)
    for key in ("name", "parentId", "sort", "status"):
        if key in payload:
            cat[key] = payload[key] or None if key == "parentId" else payload[key]
    add_operation_log(user.get("username", "admin"), "商品管理", "编辑分类", f"分类「{cat['name']}」")
    return success(cat, "更新分类成功")


@router.delete("/categories/{category_id}")
def delete_category(category_id: str, user: dict = Depends(auth_required)):
    cat = next((c for c in db.product_categories if c["id"] == category_id), None)
    if not cat:
        return fail("分类不存在", 404)
    if any(c["parentId"] == category_id for c in db.product_categories):
        return fail("该分类下存在子分类，请先删除子分类", 400)
    if any(p["categoryId"] == category_id for p in db.products):
        return fail("该分类下存在商品，无法删除", 400)
    db.product_categories.remove(cat)
    add_operation_log(user.get("username", "admin"), "商品管理", "删除分类", f"分类「{cat['name']}」")
    return success(None, "删除分类成功")


# ======================== 商品 ========================

@router.get("/{product_id}")
def get_product(product_id: str, _user: dict = Depends(auth_required)):
    product = next((p for p in db.products if p["id"] == product_id), None)
    if not product:
        return fail("商品不存在", 404)
    return success(product)


@router.post("")
def create_product(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    if not payload.get("name"):
        return fail("请输入商品名称", 400)
    seq = max([int(p["id"]) for p in db.products] + [0]) + 1
    now = now_str()
    product = {
        "id": str(seq),
        "name": payload["name"],
        "sku": payload.get("sku") or f"SKU{seq:06d}",
        "categoryId": payload.get("categoryId") or "",
        "categoryName": _category_name(payload.get("categoryId")),
        "brand": payload.get("brand") or "",
        "price": float(payload.get("price") or 0),
        "costPrice": float(payload.get("costPrice") or 0),
        "stock": int(payload.get("stock") or 0),
        "warningStock": int(payload.get("warningStock") or 20),
        "sales": int(payload.get("sales") or 0),
        "status": payload.get("status") or "draft",
        "cover": "",
        "tags": payload.get("tags") or [],
        "description": payload.get("description") or "",
        "createdAt": now,
        "updatedAt": now,
    }
    db.products.insert(0, product)
    add_operation_log(user.get("username", "admin"), "商品管理", "新增商品", f"商品「{product['name']}」")
    return success(product, "新增商品成功")


@router.put("/{product_id}")
def update_product(product_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    idx = next((i for i, p in enumerate(db.products) if p["id"] == product_id), -1)
    if idx == -1:
        return fail("商品不存在", 404)
    allowed = ("name", "sku", "categoryId", "brand", "price", "costPrice", "stock",
               "warningStock", "sales", "status", "tags", "description")
    product = db.products[idx]
    for key in allowed:
        if key in payload:
            product[key] = payload[key]
    if "categoryId" in payload:
        product["categoryName"] = _category_name(payload["categoryId"])
    product["updatedAt"] = now_str()
    add_operation_log(user.get("username", "admin"), "商品管理", "编辑商品", f"商品「{product['name']}」")
    return success(product, "更新商品成功")


@router.delete("/{product_id}")
def delete_product(product_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, p in enumerate(db.products) if p["id"] == product_id), -1)
    if idx == -1:
        return fail("商品不存在", 404)
    product = db.products.pop(idx)
    add_operation_log(user.get("username", "admin"), "商品管理", "删除商品", f"商品「{product['name']}」")
    return success(None, "删除商品成功")


@router.post("/{product_id}/transition")
def transition_product(product_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    product = next((p for p in db.products if p["id"] == product_id), None)
    if not product:
        return fail("商品不存在", 404)
    action = payload.get("action", "")
    if action == "on_sale":
        if product["status"] == "on_sale":
            return fail("商品已处于在售状态", 400)
        product["status"] = "on_sale"
        message = f"商品「{product['name']}」已上架"
        action_text = "上架商品"
    elif action == "off_shelf":
        if product["status"] != "on_sale":
            return fail("仅在售商品可以下架", 400)
        product["status"] = "off_shelf"
        message = f"商品「{product['name']}」已下架"
        action_text = "下架商品"
    else:
        return fail("不支持的操作", 400)
    product["updatedAt"] = now_str()
    add_operation_log(user.get("username", "admin"), "商品管理", action_text, f"商品「{product['name']}」")
    return success(product, message)


@router.post("/{product_id}/stock")
def adjust_stock(product_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    product = next((p for p in db.products if p["id"] == product_id), None)
    if not product:
        return fail("商品不存在", 404)
    if "stock" in payload and payload["stock"] is not None:
        product["stock"] = max(0, int(payload["stock"]))
    elif "delta" in payload and payload["delta"] is not None:
        product["stock"] = max(0, product["stock"] + int(payload["delta"]))
    else:
        return fail("请提供库存数量", 400)
    product["updatedAt"] = now_str()
    add_operation_log(user.get("username", "admin"), "商品管理", "库存调整", f"商品「{product['name']}」库存调整为 {product['stock']}")
    return success(product, f"库存已更新为 {product['stock']}")
