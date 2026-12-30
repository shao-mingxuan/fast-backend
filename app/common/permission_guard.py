"""
接口权限校验：根据 HTTP 方法与资源路径匹配权限码，校验当前登录角色的权限集合
admin 角色放行全部接口；未登录请求仍交由接口自身的 auth_required 处理
"""

from typing import Optional, Tuple

from app.common.deps import AuthError, get_active_user
from app.common.utils import get_user_permissions, verify_token

# 资源前缀 -> (只读权限码, 写入权限码)
RESOURCE_PERMISSIONS: list[Tuple[str, Tuple[str, str]]] = [
    ("/api/system/roles", ("role:read", "role:write")),
    ("/api/system/permissions", ("permission:read", "permission:write")),
    ("/api/system/dicts", ("dict:read", "dict:write")),
    ("/api/system/departments", ("dept:read", "dept:write")),
    ("/api/system/menus", ("menu:read", "menu:write")),
    ("/api/dashboard", ("dashboard:read", "dashboard:read")),
    ("/api/orders", ("order:read", "order:write")),
    ("/api/products", ("product:read", "product:write")),
    ("/api/logistics", ("logistics:read", "logistics:write")),
    ("/api/payments", ("payment:read", "payment:write")),
    ("/api/refunds", ("refund:read", "refund:write")),
    ("/api/members", ("member:read", "member:write")),
    ("/api/member-levels", ("member:read", "member:level")),
    ("/api/coupons", ("coupon:read", "coupon:write")),
    ("/api/promotions", ("promotion:read", "promotion:write")),
    ("/api/articles", ("content:read", "content:write")),
    ("/api/customers", ("customer:read", "customer:write")),
    ("/api/users", ("user:read", "user:write")),
    ("/api/logs", ("log:read", "log:write")),
    ("/api/files", ("file:read", "file:write")),
    ("/api/emails", ("email:read", "email:write")),
]


def required_permission(method: str, path: str) -> Optional[str]:
    """根据请求方法与路径推导所需权限码；返回 None 表示该接口不需要额外权限码"""
    if not path.startswith("/api"):
        return None
    if path.startswith("/api/auth") or path in ("/api/health",):
        return None

    is_read = method in ("GET", "HEAD")

    # 系统设置：读取开放给已登录用户，保存需要系统配置权限
    if path.startswith("/api/settings"):
        return None if is_read else "system:config"

    # 商品分类：读取用商品查看权限，写入用分类管理权限
    if path.startswith("/api/products/categories"):
        return "product:read" if is_read else "product:category"

    # 会员等级调整 / 积分调整：动作权限优先于通用会员写权限
    if path.startswith("/api/members/"):
        if path.endswith("/level"):
            return "member:read" if is_read else "member:level"
        if path.endswith("/points"):
            return "member:read" if is_read else "member:write"

    for prefix, (read_perm, write_perm) in RESOURCE_PERMISSIONS:
        if path == prefix or path.startswith(prefix + "/"):
            return read_perm if is_read else write_perm
    return None


def check_permission(method: str, path: str, authorization: Optional[str]) -> Optional[str]:
    """返回拒绝原因；返回 None 表示允许继续"""
    if method == "OPTIONS":
        return None
    required = required_permission(method, path)
    if not required:
        return None
    if not authorization or not authorization.startswith("Bearer "):
        # 未携带 Token 时交由 auth_required 返回统一的 401 响应
        return None
    payload = verify_token(authorization.split(" ", 1)[1])
    if not payload:
        return None

    try:
        user = get_active_user(payload)
    except AuthError as exc:
        return exc.message
    role = user.get("role")
    if role == "admin":
        return None
    permissions = get_user_permissions(role) if role else []
    if required in permissions:
        return None
    return f"无权限执行该操作（需要权限：{required}）"
