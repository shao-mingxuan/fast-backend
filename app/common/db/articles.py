"""内容(文章)数据"""

import random
from datetime import timedelta

from .helpers import BASE, format_datetime


def seed_articles() -> list:
    categories = ["技术分享", "产品动态", "公司新闻", "行业资讯", "使用教程"]
    articles = []
    for i in range(50):
        created = BASE - timedelta(days=i)
        updated = BASE - timedelta(days=max(0, i - 1))
        articles.append({
            "id": str(i + 1),
            "title": f"文章标题 {i + 1} - {random.choice(categories)}",
            "category": random.choice(categories),
            "author": random.choice(["管理员", "编辑小王", "编辑小李"]),
            "status": random.choice(["draft", "published", "archived"]),
            "viewCount": random.randrange(5000),
            "likeCount": random.randrange(200),
            "coverImage": "",
            "summary": f"这是第 {i + 1} 篇文章的摘要内容，包含了丰富的信息...",
            "content": f"<p>这是文章 {i + 1} 的正文内容...</p>",
            "tags": random.choice([["React", "TypeScript"], ["Vue", "Node.js"], ["设计", "UI"], ["运营", "增长"]]),
            "createdAt": format_datetime(created),
            "updatedAt": format_datetime(updated),
        })
    return articles
