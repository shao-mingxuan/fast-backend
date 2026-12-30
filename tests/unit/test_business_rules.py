"""
业务规则单元测试：
- 接口权限推导与校验（permission_guard）
- 订单支付/退款权益联动（business）

全部使用内存假数据（monkeypatch 替换 db），不启动服务、不连接数据库。
"""

import types

import pytest

from app.common import business, deps, permission_guard, utils


# ---------- 权限推导 ----------

@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("GET", "/api/orders", "order:read"),
        ("POST", "/api/orders", "order:write"),
        ("GET", "/api/products/categories", "product:read"),
        ("POST", "/api/products/categories", "product:category"),
        ("GET", "/api/settings", None),
        ("PUT", "/api/settings", "system:config"),
        ("GET", "/api/members/3/level", "member:read"),
        ("POST", "/api/members/3/level", "member:level"),
        ("POST", "/api/members/3/points", "member:write"),
        ("GET", "/api/health", None),
        ("POST", "/api/auth/login", None),
        ("GET", "/api/unknown-resource", None),
    ],
)
def test_required_permission(method, path, expected):
    assert permission_guard.required_permission(method, path) == expected


def test_check_permission_skips_options_and_unauthenticated():
    assert permission_guard.check_permission("OPTIONS", "/api/orders", None) is None
    assert permission_guard.check_permission("GET", "/api/orders", None) is None
    assert permission_guard.check_permission("GET", "/api/orders", "Bearer invalid") is None


def test_check_permission_admin_allowed_viewer_denied_on_write(monkeypatch):
    fake = types.SimpleNamespace(
        users=[{"id": "1", "username": "admin", "role": "admin", "status": "active"},
               {"id": "3", "username": "viewer01", "role": "viewer", "status": "active"}],
        roles=[{"name": "viewer", "permissions": ["order:read"]}],
        permissions=[{"code": "order:read"}, {"code": "order:write"}],
    )
    monkeypatch.setattr(deps, "db", fake)
    monkeypatch.setattr(utils, "db", fake)
    admin_token = utils.generate_token({"id": "1", "username": "admin", "role": "admin"})
    viewer_token = utils.generate_token({"id": "3", "username": "viewer01", "role": "viewer"})

    # admin 放行全部接口
    assert permission_guard.check_permission("POST", "/api/orders", f"Bearer {admin_token}") is None
    # viewer 有 order:read，可读不可写
    assert permission_guard.check_permission("GET", "/api/orders", f"Bearer {viewer_token}") is None
    denied = permission_guard.check_permission("POST", "/api/orders", f"Bearer {viewer_token}")
    assert denied is not None
    assert "order:write" in denied


# ---------- 订单权益联动 ----------

def _fake_db():
    return types.SimpleNamespace(
        products=[{"id": "1", "sku": "SKU001", "name": "测试商品", "stock": 5, "sales": 10}],
        customers=[{
            "id": "1", "name": "张三", "growth": 0, "points": 0, "orderCount": 1,
            "totalPurchase": 50.0, "memberLevel": "normal", "level": "normal",
        }],
        member_levels=[
            {"code": "normal", "name": "普通会员", "rank": 1, "minGrowth": 0, "status": "active"},
            {"code": "silver", "name": "银卡会员", "rank": 2, "minGrowth": 500, "status": "active"},
        ],
        coupons=[{"id": "1", "name": "满 500 减 50", "used": 1, "total": 10}],
        operation_logs=[],
        orders=[],
        refunds=[],
        payments=[],
    )


@pytest.fixture
def fake_db(monkeypatch):
    fake = _fake_db()
    monkeypatch.setattr(business, "db", fake)
    monkeypatch.setattr(utils, "db", fake)
    return fake


def _make_order(**extra):
    return {
        "id": "100",
        "orderNo": "ORD202612280100",
        "customerId": "1",
        "customerName": "张三",
        "totalAmount": 500.0,
        "items": [{"productId": "1", "sku": "SKU001", "quantity": 2}],
        "couponId": "1",
        "status": "paid",
        "timeline": [],
        **extra,
    }


def test_apply_order_benefits_deducts_stock_upgrades_member_and_redeems_coupon(fake_db):
    order = _make_order()
    notes = business.apply_order_benefits(order)

    product = fake_db.products[0]
    member = fake_db.customers[0]
    assert product["stock"] == 3
    assert product["sales"] == 12
    assert member["growth"] == 500
    assert member["points"] == 50
    assert member["orderCount"] == 2
    assert member["totalPurchase"] == 550.0
    assert member["memberLevel"] == "silver"
    assert fake_db.coupons[0]["used"] == 2
    assert order["stockDeducted"] is True
    assert order["couponRedeemed"] is True
    assert order["benefitsApplied"] is True
    assert any("会员等级由 普通会员 升级为 银卡会员" in note for note in notes)

    # 幂等：重复调用不会重复扣库存/积分
    assert business.apply_order_benefits(order) == []
    assert product["stock"] == 3
    assert member["growth"] == 500


def test_reverse_order_benefits_restores_stock_member_and_coupon(fake_db):
    order = _make_order()
    business.apply_order_benefits(order)

    notes = business.reverse_order_benefits(order)
    product = fake_db.products[0]
    member = fake_db.customers[0]
    assert product["stock"] == 5
    assert product["sales"] == 10
    assert member["growth"] == 0
    assert member["points"] == 0
    assert member["orderCount"] == 1
    assert member["totalPurchase"] == 50.0
    assert member["memberLevel"] == "normal"
    assert fake_db.coupons[0]["used"] == 1
    assert order["benefitsApplied"] is False
    assert any("会员等级调整为 普通会员" in note for note in notes)

    # 未生效的订单回退为空操作
    assert business.reverse_order_benefits(_make_order()) == []


def test_create_refund_record_clamps_amount_and_updates_order(fake_db):
    order = _make_order(status="paid", totalAmount=100.0)
    refund = business.create_refund_record(order, amount=150, reason="质量问题")

    assert refund["id"] == "1"
    assert refund["amount"] == 100.0
    assert refund["status"] == "pending_review"
    assert refund["reason"] == "质量问题"
    assert fake_db.refunds[0] is refund
    assert order["status"] == "refunding"
    assert order["refundStatus"] == "applying"
    assert order["refundFrom"] == "paid"
    assert order["timeline"][-1]["title"] == "申请退款"


def test_create_refund_record_auto_complete(fake_db):
    order = _make_order(status="shipped", totalAmount=80.0, benefitsApplied=False)
    refund = business.create_refund_record(order, auto_complete=True)

    assert refund["status"] == "refunded"
    assert [event["title"] for event in refund["timeline"]] == ["提交退款申请", "退款完成"]
    assert order["status"] == "refunded"
    assert order["refundStatus"] == "refunded"
