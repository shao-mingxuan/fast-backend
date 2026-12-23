"""用户数据"""

import random

from .helpers import ADMIN_HASH, DEFAULT_HASH, random_phone


def seed_users() -> list:
    users = [
        {"id": "1", "username": "admin", "password": ADMIN_HASH, "nickname": "超级管理员", "avatar": "",
         "email": "admin@example.com", "phone": "13800138000", "role": "admin", "status": "active",
         "departmentId": "1", "createdAt": "2024-01-01"},
        {"id": "2", "username": "editor01", "password": DEFAULT_HASH, "nickname": "编辑小王", "avatar": "",
         "email": "editor01@example.com", "phone": "13900139001", "role": "editor", "status": "active",
         "departmentId": "2", "createdAt": "2024-02-15"},
        {"id": "3", "username": "viewer01", "password": DEFAULT_HASH, "nickname": "查看者小李", "avatar": "",
         "email": "viewer01@example.com", "phone": "13700137001", "role": "viewer", "status": "active",
         "departmentId": "3", "createdAt": "2024-03-20"},
    ]
    for i in range(83):
        users.append({
            "id": str(i + 4),
            "username": f"user_{i + 1:03d}",
            "password": DEFAULT_HASH,
            "nickname": f"用户{i + 4}",
            "avatar": "",
            "email": f"user{i + 4}@example.com",
            "phone": random_phone(),
            "role": random.choice(["admin", "editor", "viewer"]),
            "status": random.choice(["active", "inactive", "locked"]),
            "departmentId": str(random.randrange(5) + 1),
            "createdAt": f"2024-{random.randrange(12) + 1:02d}-{random.randrange(28) + 1:02d}",
        })
    return users
