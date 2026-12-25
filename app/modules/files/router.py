"""
文件管理模块路由
POST   /api/files/upload             上传文件（multipart 字段名 files，支持多文件）
GET    /api/files                    文件列表
GET    /api/files/{file_id}/download 下载文件
PUT    /api/files/{file_id}/rename   重命名单个文件
POST   /api/files/batch-rename       批量重命名（前缀编号 / 查找替换）
DELETE /api/files/{file_id}          删除文件
"""

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[3]
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR") or BASE_DIR / "uploads")
MAX_FILE_SIZE = 20 * 1024 * 1024
_ILLEGAL_CHARS = re.compile(r'[\x00-\x1f<>:"|?*]')


def _upload_dir() -> Path:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return UPLOAD_DIR


def _sanitize_filename(name: str) -> str:
    cleaned = (name or "").replace("\\", "/").split("/")[-1]
    cleaned = _ILLEGAL_CHARS.sub("_", cleaned).strip().strip(".")
    return cleaned or "未命名文件"


def _with_default_ext(name: str, ext: str) -> str:
    """重命名时未填写扩展名则沿用原扩展名"""
    if Path(name).suffix or not ext:
        return name
    return f"{name}.{ext}"


def _unique_name(name: str, exclude_id: Optional[str] = None) -> str:
    existing = {f["name"].lower() for f in db.files if f["id"] != exclude_id}
    if name.lower() not in existing:
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    index = 1
    while f"{stem}_{index}{suffix}".lower() in existing:
        index += 1
    return f"{stem}_{index}{suffix}"


def _next_id() -> str:
    numeric = [int(item["id"]) for item in db.files if str(item["id"]).isdigit()]
    return str(max(numeric) + 1 if numeric else 1)


def _find(file_id: str) -> Optional[dict]:
    return next((f for f in db.files if f["id"] == file_id), None)


def _apply_rename(record: dict, raw_name: str) -> None:
    """同步修改磁盘文件名与元数据"""
    new_name = _unique_name(
        _with_default_ext(_sanitize_filename(raw_name), record.get("ext", "")),
        exclude_id=record["id"],
    )
    old_name = record["name"]
    if new_name == old_name:
        return
    old_path = UPLOAD_DIR / old_name
    new_path = UPLOAD_DIR / new_name
    if old_path.exists():
        old_path.replace(new_path)
    record["name"] = new_name
    record["ext"] = Path(new_name).suffix.lstrip(".")
    record["updatedAt"] = now_str()


@router.get("")
def list_files(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    ext: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    items = db.files
    if name:
        items = [f for f in items if name in f["name"]]
    result = paginate(items, current or 1, pageSize or 20, ext=(ext or "").lstrip("."))
    return success(result)


@router.post("/upload")
async def upload_files(files: List[UploadFile] = File(...), user: dict = Depends(auth_required)):
    if not files:
        return fail("请选择要上传的文件")
    payloads = [(item.filename or "", item.content_type or "", await item.read()) for item in files]
    oversize = [name for name, _, content in payloads if len(content) > MAX_FILE_SIZE]
    if oversize:
        return fail(f"文件超过 20MB 限制：{'、'.join(oversize)}")

    directory = _upload_dir()
    uploaded = []
    for raw_name, mime_type, content in payloads:
        name = _unique_name(_sanitize_filename(raw_name))
        (directory / name).write_bytes(content)
        record = {
            "id": _next_id(),
            "name": name,
            "ext": Path(name).suffix.lstrip("."),
            "size": len(content),
            "mimeType": mime_type or "application/octet-stream",
            "uploader": user.get("username") or "admin",
            "createdAt": now_str(),
            "updatedAt": now_str(),
        }
        db.files.insert(0, record)
        uploaded.append(record)

    add_operation_log(
        user.get("username", ""), "文件管理", "上传文件",
        "、".join(r["name"] for r in uploaded), "POST", "/api/files/upload",
    )
    return success(uploaded, f"成功上传 {len(uploaded)} 个文件")


@router.get("/{file_id}/download")
def download_file(file_id: str, _user: dict = Depends(auth_required)):
    record = _find(file_id)
    if not record:
        return fail("文件不存在", 404)
    path = UPLOAD_DIR / record["name"]
    if not path.is_file():
        return fail("文件已不存在，请重新上传", 404)
    return FileResponse(path, filename=record["name"], media_type=record.get("mimeType") or "application/octet-stream")


@router.put("/{file_id}/rename")
def rename_file(file_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    record = _find(file_id)
    if not record:
        return fail("文件不存在", 404)
    raw_name = str(payload.get("name") or "").strip()
    if not raw_name:
        return fail("请输入新的文件名")
    old_name = record["name"]
    _apply_rename(record, raw_name)
    add_operation_log(
        user.get("username", ""), "文件管理", "重命名文件",
        f"{old_name} -> {record['name']}", "PUT", f"/api/files/{file_id}/rename",
    )
    return success(record, "重命名成功")


@router.post("/batch-rename")
def batch_rename(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    ids = [str(i) for i in (payload.get("ids") or [])]
    if not ids:
        return fail("请选择要重命名的文件")
    mode = payload.get("mode") or "prefix"

    records = []
    for fid in ids:
        record = _find(fid)
        if not record:
            return fail(f"文件不存在：{fid}", 404)
        records.append(record)

    updated = []
    if mode == "prefix":
        prefix = str(payload.get("prefix") or "").strip()
        if not prefix:
            return fail("请输入文件名前缀")
        try:
            start = int(payload.get("start") if payload.get("start") not in (None, "") else 1)
            padding = int(payload.get("padding") if payload.get("padding") not in (None, "") else 2)
        except (TypeError, ValueError):
            return fail("起始序号和补零位数必须为数字")
        padding = max(1, min(padding, 6))
        for index, record in enumerate(records):
            seq = str(start + index).zfill(padding)
            ext = record.get("ext") or ""
            new_name = f"{prefix}{seq}.{ext}" if ext else f"{prefix}{seq}"
            _apply_rename(record, new_name)
            updated.append(record)
    elif mode == "replace":
        search = str(payload.get("search") or "")
        if not search:
            return fail("请输入要查找的内容")
        replacement = str(payload.get("replace") or "")
        for record in records:
            new_name = record["name"].replace(search, replacement)
            if not new_name or new_name == record["name"]:
                continue
            _apply_rename(record, new_name)
            updated.append(record)
    else:
        return fail("不支持的重命名方式")

    add_operation_log(
        user.get("username", ""), "文件管理", "批量重命名文件",
        f"mode={mode}，共 {len(updated)} 个文件", "POST", "/api/files/batch-rename",
    )
    return success({"count": len(updated), "list": updated}, f"成功重命名 {len(updated)} 个文件")


@router.delete("/{file_id}")
def delete_file(file_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, f in enumerate(db.files) if f["id"] == file_id), -1)
    if idx == -1:
        return fail("文件不存在", 404)
    record = db.files.pop(idx)
    path = UPLOAD_DIR / record["name"]
    if path.exists():
        path.unlink()
    add_operation_log(
        user.get("username", ""), "文件管理", "删除文件",
        record["name"], "DELETE", f"/api/files/{file_id}",
    )
    return success(None, "删除文件成功")
