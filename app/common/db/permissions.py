"""权限数据"""


def seed_permissions() -> list:
    permissions = []

    def add(group_code, group_name, buttons):
        menu_id = str(len(permissions) + 1)
        permissions.append({"id": menu_id, "code": group_code, "name": group_name, "type": "menu", "parentId": None})
        for code, name in buttons:
            permissions.append({
                "id": str(len(permissions) + 1),
                "code": code,
                "name": name,
                "type": "button",
                "parentId": menu_id,
            })

    permissions.append({"id": "1", "code": "admin", "name": "超级管理", "type": "menu", "parentId": None})

    add("dashboard:read", "工作台查看", [])

    add("product:read", "商品查看", [
        ("product:write", "商品编辑"),
        ("product:category", "商品分类管理"),
    ])

    add("order:read", "订单查看", [
        ("order:write", "订单编辑"),
    ])

    add("logistics:read", "物流查看", [
        ("logistics:write", "物流操作"),
    ])

    add("payment:read", "支付查看", [
        ("payment:write", "支付操作"),
    ])

    add("refund:read", "退款查看", [
        ("refund:write", "退款处理"),
    ])

    add("member:read", "会员查看", [
        ("member:write", "会员编辑"),
        ("member:level", "会员等级管理"),
    ])

    add("customer:read", "客户查看", [
        ("customer:write", "客户编辑"),
    ])

    add("marketing:read", "营销查看", [])

    add("coupon:read", "优惠券查看", [
        ("coupon:write", "优惠券编辑"),
    ])

    add("promotion:read", "活动查看", [
        ("promotion:write", "活动编辑"),
    ])

    add("content:read", "内容查看", [
        ("content:write", "内容编辑"),
    ])

    add("user:read", "用户查看", [
        ("user:write", "用户编辑"),
    ])

    add("role:read", "角色查看", [
        ("role:write", "角色编辑"),
    ])

    add("permission:read", "权限查看", [
        ("permission:write", "权限编辑"),
    ])

    add("menu:read", "菜单查看", [
        ("menu:write", "菜单编辑"),
    ])

    add("dept:read", "部门查看", [
        ("dept:write", "部门编辑"),
    ])

    add("dict:read", "字典查看", [
        ("dict:write", "字典编辑"),
    ])

    add("log:read", "日志查看", [
        ("log:write", "日志操作"),
    ])

    add("file:read", "文件查看", [
        ("file:write", "文件管理"),
    ])

    add("email:read", "邮件查看", [
        ("email:write", "邮件发送"),
    ])

    permissions.append({"id": str(len(permissions) + 1), "code": "system:config", "name": "系统配置", "type": "menu", "parentId": None})

    return permissions
