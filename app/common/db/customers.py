"""客户(CRM) / 会员数据"""

import random
from datetime import timedelta

from .helpers import BASE, random_phone

# (等级编码, 成长值下限, 成长值上限)
LEVEL_RANGES = [
    ("normal", 0, 999),
    ("silver", 1000, 4999),
    ("gold", 5000, 14999),
    ("platinum", 15000, 49999),
    ("diamond", 50000, 99999),
    ("blackgold", 100000, 300000),
]

LEGACY_LEVELS = ["vip", "normal", "potential", "inactive"]


def seed_customers() -> list:
    sources = ["官网", "推荐", "广告", "社交媒体", "线下", "小程序"]
    names = ["张三", "李四", "王五", "赵六", "钱七", "孙八", "周九", "吴十", "郑十一", "冯十二"]
    companies = ["科技A公司", "贸易B公司", "制造C公司", "服务D公司", "电商E公司"]

    customers = []
    for i in range(80):
        # 前 6 位会员分别覆盖 6 个等级，其余按权重随机
        if i < len(LEVEL_RANGES):
            level_code, low, high = LEVEL_RANGES[i]
        else:
            weights = [0.28, 0.25, 0.2, 0.14, 0.09, 0.04]
            level_code, low, high = random.choices(LEVEL_RANGES, weights=weights, k=1)[0]
        growth = random.randrange(low, min(high, low + 10000) + 1)
        status = "disabled" if random.random() < 0.1 else "active"
        created = BASE - timedelta(days=random.randrange(15, 500))
        last_order = BASE - timedelta(days=random.randrange(0, 20))
        last_follow = BASE - timedelta(days=random.randrange(0, 30))

        customers.append({
            "id": str(i + 1),
            "name": names[i % 10] + (f"({i + 1})" if i >= 10 else ""),
            "company": random.choice(companies),
            "email": f"customer{i + 1}@example.com",
            "phone": random_phone(),
            "level": random.choice(LEGACY_LEVELS),
            "memberLevel": level_code,
            "growth": growth,
            "points": growth // 10 + random.randrange(0, 500),
            "orderCount": random.randrange(1, 26),
            "status": status,
            "source": random.choice(sources),
            "lastFollowUpAt": last_follow.strftime("%Y-%m-%d"),
            "lastOrderAt": last_order.strftime("%Y-%m-%d"),
            "totalPurchase": round(random.randrange(0, 50000) + growth * random.uniform(0.01, 0.05), 2),
            "remark": "",
            "createdAt": created.strftime("%Y-%m-%d"),
        })
    return customers
