"""商品数据"""

import random
from datetime import timedelta

from .helpers import BASE, format_datetime

# 每个叶子分类下的商品：(名称, 品牌, 售价)
PRODUCT_CATALOG = {
    "7": [("商务休闲夹克", "海澜优选", 499), ("纯棉圆领T恤", "优衣库风", 99), ("修身直筒牛仔裤", "太平鸟", 299), ("轻薄羽绒服", "波司登", 899)],
    "8": [("法式碎花连衣裙", "UR", 359), ("羊毛针织开衫", "MO&Co", 599), ("高腰阔腿裤", "ZARA", 299), ("通勤西装外套", "太平鸟", 699)],
    "9": [("缓震跑步鞋", "安踏", 399), ("复古板鞋", "李宁", 329), ("透气篮球鞋", "耐克", 699), ("轻便健步鞋", "斯凯奇", 459)],
    "10": [("5G 智能手机 Pro", "华为", 4999), ("无线降噪耳机", "小米", 399), ("智能手表 S8", "Apple", 2999), ("便携充电宝", "罗马仕", 129)],
    "11": [("变频空调 1.5匹", "格力", 3299), ("对开门冰箱", "海尔", 4599), ("滚筒洗衣机", "美的", 2899), ("空气净化器", "戴森", 1999)],
    "12": [("轻薄笔记本电脑", "联想", 5999), ("机械键盘", "罗技", 399), ("高速固态硬盘", "三星", 699), ("商务投影仪", "极米", 2499)],
    "13": [("每日坚果礼盒", "三只松鼠", 99), ("芒果干组合装", "百草味", 49), ("黑巧克力礼盒", "德芙", 89), ("薯片大礼包", "乐事", 59)],
    "14": [("赣南脐橙 5斤", "果语", 69), ("山东红富士苹果", "果园直供", 59), ("有机蔬菜礼盒", "绿源", 99), ("海南金枕榴莲", "热带果园", 199)],
    "15": [("龙井春茶礼盒", "西湖", 299), ("精品挂耳咖啡", "三顿半", 89), ("精酿啤酒组合", "青岛", 129), ("气泡水整箱", "元气森林", 69)],
    "16": [("玻尿酸保湿精华", "欧莱雅", 299), ("氨基酸洁面乳", "芙丽芳丝", 129), ("防晒霜 SPF50", "安热沙", 219), ("修护面霜", "雅诗兰黛", 599)],
    "17": [("丝绒雾面口红", "兰蔻", 329), ("持久粉底液", "雅诗兰黛", 429), ("淡香水 50ml", "香奈儿", 899), ("高定眼影盘", "植村秀", 399)],
    "18": [("全棉四件套", "罗莱", 399), ("记忆棉枕芯", "水星", 159), ("纯棉浴巾套装", "洁丽雅", 99), ("北欧风地毯", "无印", 299)],
    "19": [("不粘炒锅", "苏泊尔", 199), ("智能电饭煲", "美的", 299), ("陶瓷餐具套装", "IWON", 259), ("真空保鲜盒", "乐扣", 89)],
    "20": [("可调节哑铃", "李宁", 299), ("加厚瑜伽垫", "Keep", 69), ("弹力带套装", "Keep", 49), ("折叠跑步机", "舒华", 2699)],
    "21": [("全自动帐篷", "探路者", 599), ("双肩登山包", "北面", 499), ("便携折叠椅", "牧高笛", 129), ("户外保温杯", "膳魔师", 199)],
}

TAG_POOL = ["热卖", "新品", "爆款", "精选", "限时特惠", "包邮"]


def _category_name(categories: list, category_id: str) -> str:
    cat = next((c for c in categories if c["id"] == category_id), None)
    if not cat:
        return ""
    parent = next((c for c in categories if c["id"] == cat["parentId"]), None)
    return f"{parent['name']} / {cat['name']}" if parent else cat["name"]


def seed_products(categories: list) -> list:
    products = []
    seq = 0
    for category_id, items in PRODUCT_CATALOG.items():
        for name, brand, price in items:
            seq += 1
            if seq % 7 == 0:
                status = "off_shelf"
            elif seq % 11 == 0:
                status = "draft"
            else:
                status = "on_sale"
            stock = random.randrange(0, 18) if seq % 6 == 0 else random.randrange(30, 300)
            created = BASE - timedelta(days=random.randrange(30, 300))
            updated = created + timedelta(days=random.randrange(0, 10))
            cost = round(price * random.uniform(0.45, 0.7), 2)
            products.append({
                "id": str(seq),
                "name": name,
                "sku": f"SKU{seq:06d}",
                "categoryId": category_id,
                "categoryName": _category_name(categories, category_id),
                "brand": brand,
                "price": float(price),
                "costPrice": cost,
                "stock": stock,
                "warningStock": 20,
                "sales": random.randrange(0, 2000),
                "status": status,
                "cover": "",
                "tags": random.sample(TAG_POOL, k=2),
                "description": f"{brand} {name}，品质优选，值得信赖。",
                "createdAt": format_datetime(created),
                "updatedAt": format_datetime(updated),
            })
    return products
