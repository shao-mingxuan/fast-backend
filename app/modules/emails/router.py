"""
邮件通知模块路由（模拟发送，仅生成发送记录）
GET    /api/emails          邮件记录列表
GET    /api/emails/{id}     邮件记录详情
POST   /api/emails/send     发送邮件（支持多个收件人，每个收件人生成一条记录）
DELETE /api/emails/{id}     删除邮件记录
"""

from copy import deepcopy
import hashlib
import json
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success
from app.modules.files import router as file_routes
from app.modules.files.storage import mutation, real_file
from .schemas import SendEmailInput

router = APIRouter()


def _with_availability(record: dict) -> dict:
    result = deepcopy(record)
    availability = []
    for index, aid in enumerate(record.get("attachmentIds") or []):
        current = next((f for f in db.files if f["id"] == aid), None)
        status = "deleted" if current is None else (
            "available" if real_file(file_routes.UPLOAD_DIR, current["name"]) else "missing"
        )
        names = record.get("attachmentNames") or []
        availability.append({"id": aid, "name": names[index] if index < len(names) else "", "status": status})
    result["attachmentAvailability"] = availability
    return result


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
    return success(_with_availability(record))


@router.post("/send")
def send_email(
    request: Request, payload: SendEmailInput, user: dict = Depends(auth_required),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    sender = user.get("username") or "admin"
    stable_user_id = user.get("userId") or user.get("id")
    scope = str(stable_user_id) if stable_user_id is not None else None
    fingerprint = hashlib.sha256(json.dumps({
        "to": payload.to, "subject": payload.subject, "content": payload.content,
        "attachmentIds": payload.attachmentIds,
    }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    if idempotency_key is not None:
        if scope is None:
            raise HTTPException(403, "幂等发送需要有效的用户 ID")
        if not idempotency_key or len(idempotency_key) > 200 or any(
            ord(char) < 33 or ord(char) > 126 for char in idempotency_key
        ):
            raise HTTPException(400, "Idempotency-Key 必须为 1-200 个可见 ASCII 字符")
        previous = getattr(db, "email_idempotency", {}).get(scope, {}).get(idempotency_key)
        if previous:
            if previous["fingerprint"] != fingerprint:
                raise HTTPException(409, "Idempotency-Key 已用于其他邮件")
            return deepcopy(previous["response"])
    attachments = []
    for aid in payload.attachmentIds:
        file_record = next((f for f in db.files if f["id"] == aid), None)
        if not file_record:
            return fail(f"附件不存在：{aid}")
        if not real_file(file_routes.UPLOAD_DIR, file_record["name"]):
            return fail(f"附件磁盘文件已不存在：{aid}")
        attachments.append(deepcopy(file_record))
    with mutation(request):
        sent_at, created = now_str(), []
        for addr in payload.to:
            record = {
                "id": str(uuid4()), "to": addr, "subject": payload.subject,
                "content": payload.content,
                "attachmentIds": [f["id"] for f in attachments],
                "attachmentNames": [f["name"] for f in attachments],
                "attachments": deepcopy(attachments),
                "status": "sent", "sender": sender, "sentAt": sent_at, "createdAt": sent_at,
            }
            db.emails.insert(0, record)
            created.append(record)
        add_operation_log(
            sender, "邮件通知", "发送邮件",
            f"{payload.subject} -> {len(created)} 位收件人", "POST", "/api/emails/send", request=request,
        )
        response = success({"count": len(created), "list": created}, f"已模拟发送 {len(created)} 封邮件")
        # Explicit keys only: identical content without a key remains a new send.
        # This registry lives in the current in-memory database snapshot.
        if idempotency_key is not None:
            if not hasattr(db, "email_idempotency"):
                db.email_idempotency = {}
            db.email_idempotency.setdefault(scope, {})[idempotency_key] = {
                "fingerprint": fingerprint, "response": deepcopy(response),
            }
        return response


@router.delete("/{email_id}")
def delete_email(request: Request, email_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, e in enumerate(db.emails) if e["id"] == email_id), -1)
    if idx == -1:
        return fail("邮件记录不存在", 404)
    with mutation(request):
        record = db.emails.pop(idx)
        add_operation_log(
            user.get("username", ""), "邮件通知", "删除邮件记录",
            f"{record['subject']} -> {record['to']}", "DELETE", f"/api/emails/{email_id}", request=request,
        )
        return success(None, "删除邮件记录成功")
