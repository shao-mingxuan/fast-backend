"""会员等级数据"""

from .helpers import BASE


def seed_member_levels() -> list:
    created = BASE.strftime("%Y-%m-%d")
    definitions = [
        ("normal", "普通会员", 1, 0, 100, "#8c8c8c", ["基础积分", "生日祝福"]),
        ("silver", "银卡会员", 2, 1000, 95, "#8fa3b0", ["积分 1.2 倍", "专属客服", "生日礼券"]),
        ("gold", "金卡会员", 3, 5000, 90, "#d4a017", ["积分 1.5 倍", "全场 9 折", "包邮权益", "优先发货"]),
        ("platinum", "铂金会员", 4, 15000, 85, "#5b8ff9", ["积分 2 倍", "全场 85 折", "专属客服", "免费退换", "生日双倍积分"]),
        ("diamond", "钻石会员", 5, 50000, 80, "#722ed1", ["积分 3 倍", "全场 8 折", "专属管家", "极速退款", "专属活动"]),
        ("blackgold", "黑金会员", 6, 100000, 75, "#2b2b2b", ["积分 5 倍", "全场 75 折", "尊享管家", "极速退款", "私人定制", "专属礼遇"]),
    ]
    levels = []
    for idx, (code, name, rank, min_growth, discount, color, benefits) in enumerate(definitions, start=1):
        levels.append({
            "id": str(idx),
            "code": code,
            "name": name,
            "rank": rank,
            "minGrowth": min_growth,
            "discount": discount,
            "color": color,
            "benefits": benefits,
            "description": f"成长值达到 {min_growth} 自动升级，享受 {discount / 10:.1f} 折优惠",
            "status": "active",
            "createdAt": created,
        })
    return levels
