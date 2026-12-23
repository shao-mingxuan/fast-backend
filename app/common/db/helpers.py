"""数据初始化公共工具"""

import random
from datetime import datetime

import bcrypt

BASE = datetime.now()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()


# 批量生成账号共用同一密码，避免重复做 bcrypt 运算
DEFAULT_HASH = hash_password("123456")
ADMIN_HASH = hash_password("admin")


def random_phone() -> str:
    return (
        "1"
        + str(3 + random.randrange(7))
        + str(random.randrange(10))
        + str(random.randrange(100000000)).zfill(8)
    )


def format_datetime(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def parse_datetime(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


METHOD_NAMES = {"wechat": "微信支付", "alipay": "支付宝", "unionpay": "银联支付", "balance": "余额支付"}
METHOD_PREFIX = {"wechat": "WX", "alipay": "ALI", "unionpay": "UP", "balance": "BAL"}

EXPRESS_COMPANIES = ["顺丰速运", "京东物流", "中通快递", "圆通速递", "韵达快递"]
COMPANY_PREFIX = {"顺丰速运": "SF", "京东物流": "JD", "中通快递": "ZT", "圆通速递": "YT", "韵达快递": "YD"}
