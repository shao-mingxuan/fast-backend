"""
内存数据库
按业务模块拆分数据定义，各模块共享同一份数据存储
"""

from .articles import seed_articles
from .coupons import seed_coupons
from .customers import seed_customers
from .departments import seed_departments
from .emails import seed_emails
from .dicts import seed_dicts
from .files import seed_files
from .logs import seed_login_logs, seed_operation_logs
from .member_levels import seed_member_levels
from .menus import seed_menus
from .orders import seed_orders
from .payments import seed_payments
from .permissions import seed_permissions
from .product_categories import seed_product_categories
from .products import seed_products
from .promotions import seed_promotions
from .refunds import seed_refunds
from .roles import seed_roles
from .settings import seed_settings
from .shipments import seed_shipments
from .users import seed_users


class Database:
    def __init__(self) -> None:
        # ---------- 系统 / 权限 ----------
        self.users = seed_users()
        self.permissions = seed_permissions()
        self.roles = seed_roles([p["code"] for p in self.permissions])
        self.dicts = seed_dicts()
        self.departments = seed_departments()
        self.menus = seed_menus()
        self.settings = seed_settings()

        # ---------- 电商业务 ----------
        self.member_levels = seed_member_levels()
        self.product_categories = seed_product_categories()
        self.products = seed_products(self.product_categories)
        self.customers = seed_customers()
        self.orders = seed_orders(self.customers, self.products)
        self.payments = seed_payments(self.orders)
        self.shipments = seed_shipments(self.orders)
        self.refunds = seed_refunds(self.orders)
        self.coupons = seed_coupons()
        self.promotions = seed_promotions()
        self.articles = seed_articles()
        self.files = seed_files()
        self.emails = seed_emails()
        self.email_idempotency = {}

        # ---------- 日志 / Token ----------
        self.operation_logs = seed_operation_logs()
        self.login_logs = seed_login_logs()
        self.refresh_tokens = {}
        self.auth_session_versions = {}


db = Database()
