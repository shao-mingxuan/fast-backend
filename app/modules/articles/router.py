"""
内容(文章)管理模块路由
GET    /api/articles
GET    /api/articles/:id
POST   /api/articles
PUT    /api/articles/:id
DELETE /api/articles/:id
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import fail, now_str, paginate, success

router = APIRouter()


@router.get("")
def list_articles(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    title: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    author: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.articles,
        current=current or 1,
        pageSize=pageSize or 20,
        title=title,
        status=status,
        category=category,
        author=author,
    )
    return success(result)


@router.get("/{article_id}")
def get_article(article_id: str, _user: dict = Depends(auth_required)):
    article = next((a for a in db.articles if a["id"] == article_id), None)
    if not article:
        return fail("文章不存在", 404)
    return success(article)


@router.post("")
def create_article(payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    new_article = {
        "id": str(len(db.articles) + 1),
        "title": payload.get("title"),
        "category": payload.get("category"),
        "author": payload.get("author"),
        "status": payload.get("status") or "draft",
        "viewCount": 0,
        "likeCount": 0,
        "coverImage": payload.get("coverImage") or "",
        "summary": payload.get("summary") or "",
        "content": payload.get("content") or "",
        "tags": payload.get("tags") or [],
        "createdAt": now_str(),
        "updatedAt": now_str(),
    }
    db.articles.insert(0, new_article)
    return success(new_article, "新增文章成功")


@router.put("/{article_id}")
def update_article(article_id: str, payload: Dict[str, Any] = Body(default={}), _user: dict = Depends(auth_required)):
    idx = next((i for i, a in enumerate(db.articles) if a["id"] == article_id), -1)
    if idx == -1:
        return fail("文章不存在", 404)
    db.articles[idx] = {**db.articles[idx], **payload, "updatedAt": now_str()}
    return success(db.articles[idx], "更新文章成功")


@router.delete("/{article_id}")
def delete_article(article_id: str, _user: dict = Depends(auth_required)):
    idx = next((i for i, a in enumerate(db.articles) if a["id"] == article_id), -1)
    if idx == -1:
        return fail("文章不存在", 404)
    db.articles.pop(idx)
    return success(None, "删除文章成功")
