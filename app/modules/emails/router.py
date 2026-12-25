"""
邮件通知模块路由（模拟发送，仅生成发送记录）
GET    /api/emails          邮件记录列表
GET    /api/emails/{id}     邮件记录详情
POST   /api/emails/send     发送邮件（支持多个收件人，每个收件人生成一条记录）
DELETE /api/emails/{id}     删除邮件记录
"""

import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success

router = APIRouter()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _parse_recipients(raw: Any) -> List[str]:
    if isinstance(raw, str):
        parts = re.split(r"[,;，；\s]+", raw)
    elif isinstance(raw, (list, tuple)):
        parts = [str(item) for item in raw]
    else:
        parts = []
    recipients: List[str] = []
    for part in parts:
        addr = part.strip()
        if addr and addr not in recipients:
            recipients.append(addr)
    return recipients


def _next_id() -> str:
    numeric = [int(item["id"]) for item in db.emails if str(item["id"]).isdigit()]
    return str(max(numeric) + 1 if numeric else 1)


@router.get("")
def list_emails(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    subject: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    items = db.emails
    if keyword:
        kw = keyword.lower()
        items = [
            e for e in items
            if kw in (e.get("subject") or "").lower()
            or kw in (e.get("to") or "").lower()
            or kw in (e.get("content") or "").lower()
        ]
    result = paginate(items, current or 1, pageSize or 20, subject=subject, status=status)
    return success(result)


@router.get("/{email_id}")
def get_email(email_id: str, _user: dict = Depends(auth_required)):
    record = next((e for e in db.emails if e["id"] == email_id), None)
    if not record:
        return fail("邮件记录不存在", 404)
    return success(record)


@router.post("/send")
def send_email(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    recipients = _parse_recipients(payload.get("to") or payload.get("recipients"))
    if not recipients:
        return fail("请输入收件人邮箱")
    invalid = [r for r in recipients if not EMAIL_RE.match(r)]
    if invalid:
        return fail(f"邮箱格式不正确：{'、'.join(invalid)}")
    subject = str(payload.get("subject") or "").strip()
    if not subject:
        return fail("请输入邮件主题")
    content = str(payload.get("content") or "").strip()
    if not content:
        return fail("请输入邮件正文")

    attachment_ids = [str(i) for i in (payload.get("attachmentIds") or [])]
    attachments = []
    for aid in attachment_ids:
        file_record = next((f for f in db.files if f["id"] == aid), None)
        if not file_record:
            return fail(f"附件不存在：{aid}")
        attachments.append(file_record)

    sender = user.get("username") or "admin"
    sent_at = now_str()
    created = []
    for addr in recipients:
        record = {
            "id": _next_id(),
            "to": addr,
            "subject": subject,
            "content": content,
            "attachmentIds": [f["id"] for f in attachments],
            "attachmentNames": [f["name"] for f in attachments],
            "status": "sent",
            "sender": sender,
            "sentAt": sent_at,
            "createdAt": sent_at,
        }
        db.emails.insert(0, record)
        created.append(record)

    add_operation_log(
        sender, "邮件通知", "发送邮件",
        f"{subject} -> {len(created)} 位收件人", "POST", "/api/emails/send",
    )
    return success({"count": len(created), "list": created}, f"已模拟发送 {len(created)} 封邮件")


@router.delete("/{email_id}")
def delete_email(email_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, e in enumerate(db.emails) if e["id"] == email_id), -1)
    if idx == -1:
        return fail("邮件记录不存在", 404)
    record = db.emails.pop(idx)
    add_operation_log(
        user.get("username", ""), "邮件通知", "删除邮件记录",
        f"{record['subject']} -> {record['to']}", "DELETE", f"/api/emails/{email_id}",
    )
    return success(None, "删除邮件记录成功")
