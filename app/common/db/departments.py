"""部门数据"""


def seed_departments() -> list:
    return [
        {"id": "1", "name": "总公司", "parentId": None, "leader": "张总", "sort": 1, "status": "active"},
        {"id": "2", "name": "技术部", "parentId": "1", "leader": "李经理", "sort": 1, "status": "active"},
        {"id": "3", "name": "运营部", "parentId": "1", "leader": "王经理", "sort": 2, "status": "active"},
        {"id": "4", "name": "市场部", "parentId": "1", "leader": "赵经理", "sort": 3, "status": "active"},
        {"id": "5", "name": "财务部", "parentId": "1", "leader": "孙经理", "sort": 4, "status": "active"},
        {"id": "6", "name": "前端组", "parentId": "2", "leader": "陈组长", "sort": 1, "status": "active"},
        {"id": "7", "name": "后端组", "parentId": "2", "leader": "刘组长", "sort": 2, "status": "active"},
        {"id": "8", "name": "测试组", "parentId": "2", "leader": "周组长", "sort": 3, "status": "active"},
    ]
