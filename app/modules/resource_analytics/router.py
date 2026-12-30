from collections import Counter, defaultdict
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query

from app.common.db import db
from app.common.deps import AuthError, auth_required
from app.common.utils import get_user_permissions, now_str, success
from app.modules.files import router as files_module
from app.modules.files.storage import real_file

router = APIRouter()


def _date(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except (ValueError, TypeError):
        return None


def _size(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError, OverflowError):
        return 0


def _available(record):
    if not record:
        return False
    return real_file(files_module.UPLOAD_DIR, str(record.get("name", "")))


def analyze_resources(files, emails, days, today=None):
    today = today or datetime.now().date()
    start = today - timedelta(days=days - 1)
    daily = {(start + timedelta(days=index)).isoformat(): {"fileCount": 0, "totalBytes": 0, "emailCount": 0} for index in range(days)}
    selected_files = []
    selected_emails = []
    invalid_file_dates = invalid_email_dates = 0
    for record in files:
        date = _date(record.get("createdAt"))
        if date is None:
            invalid_file_dates += 1
        elif start <= date <= today:
            selected_files.append(record)
            point = daily[date.isoformat()]
            point["fileCount"] += 1
            point["totalBytes"] += _size(record.get("size"))
    for record in emails:
        date = _date(record.get("createdAt"))
        if date is None:
            invalid_email_dates += 1
        elif start <= date <= today:
            selected_emails.append(record)
            daily[date.isoformat()]["emailCount"] += 1
    types = defaultdict(lambda: {"count": 0, "totalBytes": 0})
    for record in selected_files:
        name = str(record.get("ext") or "无扩展名").lower()
        types[name]["count"] += 1
        types[name]["totalBytes"] += _size(record.get("size"))
    recipients = Counter(str(record.get("to") or "未知收件人") for record in selected_emails)
    file_index = {str(record.get("id")): record for record in files}
    attachment_references = missing_attachments = 0
    availability = {key: _available(record) for key, record in file_index.items()}
    for record in selected_emails:
        for file_id in record.get("attachmentIds") or []:
            attachment_references += 1
            if not availability.get(str(file_id), False):
                missing_attachments += 1
    return {
        "days": days,
        "generatedAt": now_str(),
        "summary": {
            "fileCount": len(selected_files),
            "totalBytes": sum(_size(record.get("size")) for record in selected_files),
            "emailCount": len(selected_emails),
            "recipientCount": len(recipients),
            "attachmentReferences": attachment_references,
        },
        "daily": [{"date": date, **point} for date, point in daily.items()],
        "fileTypes": [{"name": name, **value} for name, value in sorted(types.items(), key=lambda item: (-item[1]["count"], item[0]))],
        "topRecipients": [{"name": name, "count": count} for name, count in sorted(recipients.items(), key=lambda item: (-item[1], item[0]))[:10]],
        "quality": {
            "missingFiles": sum(not availability.get(str(record.get("id")), False) for record in selected_files),
            "missingAttachments": missing_attachments,
            "invalidFileDates": invalid_file_dates,
            "invalidEmailDates": invalid_email_dates,
        },
        "notes": [
            "统计窗口包含今日，按当前保留记录的创建日期统计；删除的记录不计入历史累计。",
            "邮件数量表示模拟发送记录，不代表真实投递数量或投递成功率。",
            "缺失文件仅检查窗口内文件；缺失附件按窗口内邮件的引用次数统计，检查全量当前文件。",
            "无效日期统计覆盖全部当前记录，这些记录不计入时间趋势。",
            "尚未采集自动化任务执行记录，不提供任务耗时、成功率或失败阶段。",
        ],
    }


def analysis_user(user=Depends(auth_required)):
    record = next((record for record in db.users if str(record["id"]) == str(user.get("userId"))), None)
    if not record:
        raise AuthError("用户不存在", 401)
    permissions = get_user_permissions(record["role"])
    if record["role"] != "admin" and not {"file:read", "email:read"}.issubset(permissions):
        raise AuthError("资源分析需要文件和邮件查看权限", 403)
    return user


@router.get("")
def resource_analytics(days: int = Query(default=30, ge=7, le=90), _user=Depends(analysis_user)):
    if days not in (7, 30, 90):
        raise HTTPException(422, "统计窗口仅支持 7、30、90 天")
    return success(analyze_resources(db.files, db.emails, days))
