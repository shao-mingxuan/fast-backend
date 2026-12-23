"""日志数据（操作日志、登录日志）"""

import random
from datetime import timedelta

from .helpers import BASE, format_datetime


def seed_operation_logs() -> list:
    actions = ["登录", "新增用户", "编辑用户", "删除用户", "新增角色", "编辑角色", "导出数据", "修改配置", "新增订单", "发布文章"]
    modules = ["认证", "用户管理", "角色管理", "系统配置", "订单管理", "内容管理"]
    logs = []
    for i in range(200):
        logs.append({
            "id": str(i + 1),
            "module": random.choice(modules),
            "action": random.choice(actions),
            "operator": random.choice(["admin", "editor01", "viewer01"]),
            "method": random.choice(["GET", "POST", "PUT", "DELETE"]),
            "url": "/api/xxx",
            "ip": f"192.168.{random.randrange(255)}.{random.randrange(255)}",
            "status": "success" if random.random() > 0.1 else "fail",
            "detail": "",
            "createdAt": format_datetime(BASE - timedelta(hours=i)),
        })
    return logs


def seed_login_logs() -> list:
    logs = []
    for i in range(100):
        ok = random.random() > 0.15
        logs.append({
            "id": str(i + 1),
            "username": random.choice(["admin", "editor01", "viewer01", f"user_{random.randrange(86) + 1:03d}"]),
            "ip": f"192.168.{random.randrange(255)}.{random.randrange(255)}",
            "location": random.choice(["北京", "上海", "广州", "深圳", "杭州"]),
            "browser": random.choice(["Chrome 120", "Firefox 118", "Safari 17", "Edge 120"]),
            "os": random.choice(["Windows 11", "macOS 14", "Linux"]),
            "status": "success" if ok else "fail",
            "message": "登录成功" if ok else "密码错误",
            "createdAt": format_datetime(BASE - timedelta(hours=i)),
        })
    return logs
