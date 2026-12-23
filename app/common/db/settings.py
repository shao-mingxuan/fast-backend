"""系统设置数据"""


def seed_settings() -> dict:
    return {
        "siteName": "Nexus 电商管理后台",
        "servicePhone": "400-888-8888",
        "defaultPageSize": 20,
        "maintenanceMode": False,
        "autoConfirmDays": 7,
        "refundDeadlineDays": 7,
        "orderTimeoutMinutes": 30,
        "freeShippingThreshold": 99,
        "defaultWarningStock": 20,
        "notifyNewOrder": True,
        "notifyRefund": True,
        "notifyLowStock": True,
        "dailyReport": False,
        "passwordMinLength": 6,
        "loginFailLimit": 5,
        "sessionTimeoutHours": 8,
        "twoFactorAuth": False,
    }
