"""
初始化 / 重置 Neon 数据库

用法：
    python init_db.py            # 建表；空库写入演示种子数据，已有数据保持不变
    python init_db.py --reset    # 清空 app_state 并重新写入演示种子数据
    python init_db.py --check    # 仅查看数据库连接与集合文档数
"""

import argparse
import os
import sys

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

from app.common.persistence import db_persistence


def main() -> None:
    parser = argparse.ArgumentParser(description="Nexus Admin Backend 数据库初始化工具")
    parser.add_argument("--reset", action="store_true", help="清空数据表并重新写入演示种子数据")
    parser.add_argument("--check", action="store_true", help="仅检查数据库连接并输出各集合文档数")
    args = parser.parse_args()

    if not os.getenv("DATABASE_URL", "").strip():
        print("未检测到 DATABASE_URL，请先在 fast-backend/.env 或部署平台环境变量中配置 Neon 连接串。")
        sys.exit(1)

    if args.check:
        # 已配置数据库时 initialize 会加载数据库数据
        db_persistence.initialize()
    elif args.reset:
        count = db_persistence.reset_to_seed()
        print(f"已清空并重新写入 {count} 个集合的种子数据")
    else:
        db_persistence.initialize()

    print(f"数据库：{db_persistence.safe_url or '(未连接)'}")
    print("集合文档数：")
    for name, count in db_persistence.summary().items():
        print(f"  - {name}: {count}")


if __name__ == "__main__":
    main()
