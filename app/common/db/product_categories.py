"""商品分类数据"""


def seed_product_categories() -> list:
    return [
        {"id": "1", "name": "服饰鞋包", "parentId": None, "sort": 1, "status": "active", "productCount": 0},
        {"id": "2", "name": "数码家电", "parentId": None, "sort": 2, "status": "active", "productCount": 0},
        {"id": "3", "name": "食品生鲜", "parentId": None, "sort": 3, "status": "active", "productCount": 0},
        {"id": "4", "name": "美妆个护", "parentId": None, "sort": 4, "status": "active", "productCount": 0},
        {"id": "5", "name": "家居生活", "parentId": None, "sort": 5, "status": "active", "productCount": 0},
        {"id": "6", "name": "运动户外", "parentId": None, "sort": 6, "status": "active", "productCount": 0},
        {"id": "7", "name": "男装", "parentId": "1", "sort": 1, "status": "active", "productCount": 0},
        {"id": "8", "name": "女装", "parentId": "1", "sort": 2, "status": "active", "productCount": 0},
        {"id": "9", "name": "运动鞋", "parentId": "1", "sort": 3, "status": "active", "productCount": 0},
        {"id": "10", "name": "手机数码", "parentId": "2", "sort": 1, "status": "active", "productCount": 0},
        {"id": "11", "name": "家用电器", "parentId": "2", "sort": 2, "status": "active", "productCount": 0},
        {"id": "12", "name": "电脑办公", "parentId": "2", "sort": 3, "status": "active", "productCount": 0},
        {"id": "13", "name": "休闲零食", "parentId": "3", "sort": 1, "status": "active", "productCount": 0},
        {"id": "14", "name": "生鲜果蔬", "parentId": "3", "sort": 2, "status": "active", "productCount": 0},
        {"id": "15", "name": "茶酒饮料", "parentId": "3", "sort": 3, "status": "active", "productCount": 0},
        {"id": "16", "name": "面部护肤", "parentId": "4", "sort": 1, "status": "active", "productCount": 0},
        {"id": "17", "name": "彩妆香水", "parentId": "4", "sort": 2, "status": "active", "productCount": 0},
        {"id": "18", "name": "家纺布艺", "parentId": "5", "sort": 1, "status": "active", "productCount": 0},
        {"id": "19", "name": "厨房用品", "parentId": "5", "sort": 2, "status": "active", "productCount": 0},
        {"id": "20", "name": "健身器材", "parentId": "6", "sort": 1, "status": "active", "productCount": 0},
        {"id": "21", "name": "户外装备", "parentId": "6", "sort": 2, "status": "active", "productCount": 0},
    ]
