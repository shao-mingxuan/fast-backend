"""优惠券数据"""

import random
from datetime import timedelta

from .helpers import BASE, format_datetime


def seed_coupons() -> list:
    definitions = [
        ("新人专享券", "full_reduction", 100, 20, 100, "active"),
        ("满 200 减 30", "full_reduction", 200, 30, 100, "active"),
        ("满 500 减 80", "full_reduction", 500, 80, 100, "active"),
        ("全场 9 折券", "discount", 0, 0, 100, "active"),
        ("全场 8.5 折券", "discount", 0, 0, 100, "paused"),
        ("会员免邮券", "free_shipping", 0, 0, 100, "active"),
        ("618 大促满减券", "full_reduction", 300, 50, 100, "ended"),
        ("双旦狂欢折扣券", "discount", 0, 0, 100, "draft"),
        ("生鲜专享满减券", "full_reduction", 99, 15, 100, "active"),
        ("数码家电大额券", "full_reduction", 1000, 150, 100, "active"),
        ("周末免邮券", "free_shipping", 0, 0, 100, "paused"),
        ("清仓特惠券", "full_reduction", 150, 25, 100, "ended"),
    ]
    coupons = []
    for idx, (name, ctype, threshold, amount, total, status) in enumerate(definitions, start=1):
        used = 0
        if status in ("active", "paused", "ended"):
            used = random.randrange(1, total)
        created = BASE - timedelta(days=random.randrange(5, 120))
        start = created
        end = created + timedelta(days=30)
        coupons.append({
            "id": str(idx),
            "name": name,
            "code": f"CPN{1000 + idx * 7}",
            "type": ctype,
            "threshold": float(threshold),
            "amount": float(amount),
            "discount": 90 if ctype == "discount" else 100,
            "total": total,
            "used": used,
            "status": status,
            "startAt": format_datetime(start),
            "endAt": format_datetime(end),
            "description": f"{name}，数量有限，先到先得",
            "createdAt": format_datetime(created),
        })
    return coupons
