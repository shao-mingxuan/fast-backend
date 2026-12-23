"""营销活动数据"""

import random
from datetime import timedelta

from .helpers import BASE, format_datetime


def seed_promotions() -> list:
    definitions = [
        ("年货节限时秒杀", "seckill", "active"),
        ("周末满减狂欢", "full_reduction", "active"),
        ("新人首单立减", "new_user", "active"),
        ("夏季清仓秒杀", "seckill", "ended"),
        ("三人拼团享好价", "group_buy", "active"),
        ("会员日专属折扣", "full_reduction", "paused"),
        ("双十二大促", "seckill", "ended"),
        ("春季新品预售", "new_user", "draft"),
        ("开学季数码活动", "group_buy", "active"),
        ("家居焕新满减", "full_reduction", "draft"),
    ]
    promotions = []
    for idx, (name, ptype, status) in enumerate(definitions, start=1):
        created = BASE - timedelta(days=random.randrange(5, 90))
        start = created + timedelta(days=random.randrange(0, 5))
        end = start + timedelta(days=random.randrange(7, 30))
        budget = float(random.randrange(10, 100) * 1000)
        used_budget = 0.0
        sales = 0
        if status in ("active", "paused", "ended"):
            used_budget = round(budget * random.uniform(0.1, 0.9), 2)
            sales = random.randrange(50, 2000)
        promotions.append({
            "id": str(idx),
            "name": name,
            "type": ptype,
            "status": status,
            "startAt": format_datetime(start),
            "endAt": format_datetime(end),
            "productCount": random.randrange(3, 30),
            "budget": budget,
            "usedBudget": used_budget,
            "sales": sales,
            "description": f"{name}，助力店铺销量增长",
            "createdAt": format_datetime(created),
        })
    return promotions
