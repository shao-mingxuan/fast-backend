"""角色数据"""

LEVEL_NAMES = {1: "L1 决策层", 2: "L2 管理层", 3: "L3 执行层", 4: "L4 服务层", 5: "L5 外部协作者"}


def _pick(all_codes: list, prefixes: tuple) -> list:
    return [c for c in all_codes if c.split(":")[0] in prefixes]


def seed_roles(permission_codes: list) -> list:
    read_only = [c for c in permission_codes if c.endswith(":read") and c != "marketing:read"] + ["marketing:read"]

    return [
        {
            "id": "1", "name": "admin", "label": "超级管理员", "level": 1, "levelName": LEVEL_NAMES[1],
            "dataScope": "all", "description": "拥有所有权限", "userCount": 1, "status": "active",
            "permissions": list(permission_codes), "createdAt": "2024-01-01",
        },
        {
            "id": "2", "name": "ops_manager", "label": "运营主管", "level": 2, "levelName": LEVEL_NAMES[2],
            "dataScope": "all", "description": "统筹订单、商品与营销运营", "userCount": 2, "status": "active",
            "permissions": _pick(permission_codes, ("dashboard", "product", "order", "logistics", "payment", "refund", "member", "customer", "marketing", "coupon", "promotion", "file", "email")),
            "createdAt": "2024-01-10",
        },
        {
            "id": "3", "name": "editor", "label": "编辑者", "level": 3, "levelName": LEVEL_NAMES[3],
            "dataScope": "department", "description": "可编辑内容与订单", "userCount": 18, "status": "active",
            "permissions": ["dashboard:read", "user:read", "content:read", "content:write", "product:read", "order:read", "customer:read", "member:read", "file:read", "file:write"],
            "createdAt": "2024-02-01",
        },
        {
            "id": "4", "name": "viewer", "label": "查看者", "level": 4, "levelName": LEVEL_NAMES[4],
            "dataScope": "self", "description": "仅查看权限", "userCount": 42, "status": "active",
            "permissions": ["dashboard:read", "user:read", "content:read", "order:read", "product:read", "customer:read", "member:read", "file:read"],
            "createdAt": "2024-02-01",
        },
        {
            "id": "5", "name": "auditor", "label": "审计员", "level": 2, "levelName": LEVEL_NAMES[2],
            "dataScope": "all", "description": "审计与日志查看", "userCount": 8, "status": "active",
            "permissions": ["dashboard:read", "log:read", "order:read", "payment:read", "refund:read", "user:read", "role:read"],
            "createdAt": "2024-03-01",
        },
        {
            "id": "6", "name": "support", "label": "客服专员", "level": 4, "levelName": LEVEL_NAMES[4],
            "dataScope": "self", "description": "处理订单售后与会员咨询", "userCount": 6, "status": "active",
            "permissions": ["dashboard:read", "order:read", "order:write", "product:read", "logistics:read", "refund:read", "refund:write", "member:read", "customer:read", "coupon:read"],
            "createdAt": "2024-04-01",
        },
        {
            "id": "7", "name": "partner", "label": "外部协作者", "level": 5, "levelName": LEVEL_NAMES[5],
            "dataScope": "custom", "description": "限定范围的协作账号", "userCount": 0, "status": "disabled",
            "permissions": ["dashboard:read", "content:read"],
            "createdAt": "2024-05-01",
        },
    ]
