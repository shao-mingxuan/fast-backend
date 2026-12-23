"""字典数据"""


def seed_dicts() -> list:
    return [
        {"id": "1", "code": "user_status", "name": "用户状态", "description": "用户状态枚举", "items": [
            {"label": "正常", "value": "active", "sort": 1},
            {"label": "停用", "value": "inactive", "sort": 2},
            {"label": "锁定", "value": "locked", "sort": 3},
        ]},
        {"id": "2", "code": "user_role", "name": "用户角色", "description": "系统角色枚举", "items": [
            {"label": "管理员", "value": "admin", "sort": 1},
            {"label": "编辑者", "value": "editor", "sort": 2},
            {"label": "查看者", "value": "viewer", "sort": 3},
        ]},
        {"id": "3", "code": "yes_no", "name": "是否", "description": "布尔值枚举", "items": [
            {"label": "是", "value": "1", "sort": 1},
            {"label": "否", "value": "0", "sort": 2},
        ]},
        {"id": "4", "code": "order_status", "name": "订单状态", "description": "订单状态枚举", "items": [
            {"label": "待付款", "value": "pending", "sort": 1},
            {"label": "已付款", "value": "paid", "sort": 2},
            {"label": "已发货", "value": "shipped", "sort": 3},
            {"label": "已完成", "value": "completed", "sort": 4},
            {"label": "已取消", "value": "cancelled", "sort": 5},
            {"label": "退款中", "value": "refunding", "sort": 6},
        ]},
        {"id": "5", "code": "content_status", "name": "内容状态", "description": "内容发布状态", "items": [
            {"label": "草稿", "value": "draft", "sort": 1},
            {"label": "已发布", "value": "published", "sort": 2},
            {"label": "已下架", "value": "archived", "sort": 3},
        ]},
    ]
