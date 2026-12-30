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
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from starlette.formparsers import MultiPartException
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, now_str, paginate, success
from .storage import backup_file, move_no_replace, mutation, real_file, register, safe_path

class UploadBoundedRoute(APIRoute):
    """Bound wire bytes before multipart parsing, including chunked requests."""
    def get_route_handler(self):
        original = super().get_route_handler()
        if not self.path.endswith("/upload"):
            return original

        async def bounded(request: Request):
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    size = int(content_length)
                except ValueError:
                    raise HTTPException(400, "非法 Content-Length")
                if size < 0:
                    raise HTTPException(400, "非法 Content-Length")
                if size > MAX_TOTAL_SIZE:
                    raise HTTPException(413, "上传请求不能超过 100MB")
            receive = request.receive
            total, exceeded = 0, False

            async def limited_receive():
                nonlocal total, exceeded
                try:
                    message = await receive()
                except StarletteHTTPException as exc:
                    if exc.status_code == 413:
                        exceeded = True
                        # Translate an outer body guard's failure as well so
                        # MultiPartParser closes already-spooled temp files.
                        raise MultiPartException("上传请求不能超过大小限制") from exc
                    raise
                if message["type"] == "http.request":
                    total += len(message.get("body", b""))
                    if total > MAX_TOTAL_SIZE:
                        exceeded = True
                        # MultiPartParser closes its temporary files on this error.
                        raise MultiPartException("上传请求不能超过 100MB")
                return message

            request._receive = limited_receive
            try:
                return await original(request)
            except StarletteHTTPException:
                if exceeded:
                    raise HTTPException(413, "上传请求不能超过 100MB")
                raise
        return bounded


router = APIRouter(route_class=UploadBoundedRoute)

BASE_DIR = Path(__file__).resolve().parents[3]
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR") or BASE_DIR / "uploads")
MAX_FILE_SIZE = 20 * 1024 * 1024
MAX_TOTAL_SIZE = 100 * 1024 * 1024
MAX_FILES = 20
MAX_FILENAME_BYTES = 240
CHUNK_SIZE = 1024 * 1024
_ILLEGAL_CHARS = re.compile(r'[\x00-\x1f<>:"|?*]')


def _upload_dir() -> Path:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return UPLOAD_DIR


def _sanitize_filename(name: str) -> str:
    cleaned = (name or "").replace("\\", "/").split("/")[-1]
    cleaned = _ILLEGAL_CHARS.sub("_", cleaned).strip().strip(".")
    cleaned = cleaned or "未命名文件"
    _check_name(cleaned)
    return cleaned


def _check_name(name: str) -> None:
    try:
        length = len(name.encode("utf-8"))
    except UnicodeEncodeError:
        raise HTTPException(400, "文件名必须为有效 Unicode 字符")
    if length > MAX_FILENAME_BYTES:
        raise HTTPException(400, "文件名不能超过 240 字节")


def _with_default_ext(name: str, ext: str) -> str:
    """重命名时未填写扩展名则沿用原扩展名"""
    if Path(name).suffix or not ext:
        return name
    return f"{name}.{ext}"


def _unique_name(name: str, exclude_id: Optional[str] = None) -> str:
    directory = _upload_dir()
    existing = {f["name"].casefold() for f in db.files if f["id"] != exclude_id}
    existing.update(p.name.casefold() for p in directory.iterdir())
    original = _find(exclude_id) if exclude_id else None
    if original and name == original["name"]:
        _check_name(name)
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, index = name, 1
    while candidate.casefold() in existing:
        tail = f"_{index}{suffix}"
        budget = MAX_FILENAME_BYTES - len(tail.encode("utf-8"))
        if budget < 1:
            raise HTTPException(400, "文件扩展名过长")
        shortened = stem.encode("utf-8")[:budget].decode("utf-8", errors="ignore") or "_"
        candidate = f"{shortened}{tail}"
        index += 1
    _check_name(candidate)
    return candidate


def _find(file_id: str) -> Optional[dict]:
    return next((f for f in db.files if f["id"] == file_id), None)


def _apply_rename(request: Request, record: dict, raw_name: str) -> None:
    old_path = safe_path(UPLOAD_DIR, record["name"])
    if not real_file(UPLOAD_DIR, record["name"]):
        raise HTTPException(404, "文件已不存在，不能重命名")
    new_name = _unique_name(
        _with_default_ext(_sanitize_filename(raw_name), record.get("ext", "")),
        exclude_id=record["id"],
    )
    if new_name == record["name"]:
        return
    new_path = safe_path(UPLOAD_DIR, new_name)
    move_no_replace(old_path, new_path)
    register(request, "rollback_actions", lambda: move_no_replace(new_path, old_path))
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
async def upload_files(request: Request, files: List[UploadFile] = File(...), user: dict = Depends(auth_required)):
    if not files:
        return fail("请选择要上传的文件")
    try:
        with mutation(request):
            if len(files) > MAX_FILES:
                raise HTTPException(413, "每次最多上传 20 个文件")
            directory = _upload_dir()
            uploaded, total = [], 0
            for item in files:
                name = _unique_name(_sanitize_filename(item.filename or ""))
                path = safe_path(directory, name)
                fd, temporary_name = tempfile.mkstemp(prefix=".resource-", dir=directory)
                temporary = Path(temporary_name)
                register(request, "rollback_actions", lambda p=temporary: p.unlink(missing_ok=True))
                size = 0
                with os.fdopen(fd, "wb") as stream:
                    while chunk := await item.read(CHUNK_SIZE):
                        size += len(chunk)
                        total += len(chunk)
                        if size > MAX_FILE_SIZE:
                            raise HTTPException(413, "单个文件不能超过 20MB")
                        if total > MAX_TOTAL_SIZE:
                            raise HTTPException(413, "上传总大小不能超过 100MB")
                        stream.write(chunk)
                    stream.flush()
                    os.fsync(stream.fileno())
                move_no_replace(temporary, path)
                register(request, "rollback_actions", lambda p=path: p.unlink(missing_ok=True))
                record = {
                    "id": str(uuid4()), "name": name,
                    "ext": Path(name).suffix.lstrip("."), "size": size,
                    "mimeType": item.content_type or "application/octet-stream",
                    "uploader": user.get("username") or "admin",
                    "createdAt": now_str(), "updatedAt": now_str(),
                }
                db.files.insert(0, record)
                uploaded.append(record)
            add_operation_log(
                user.get("username", ""), "文件管理", "上传文件",
                "、".join(r["name"] for r in uploaded), "POST", "/api/files/upload", request=request,
            )
            return success(uploaded, f"成功上传 {len(uploaded)} 个文件")
    finally:
        for item in files:
            await item.close()


@router.get("/{file_id}/download")
def download_file(file_id: str, _user: dict = Depends(auth_required)):
    record = _find(file_id)
    if not record:
        return fail("文件不存在", 404)
    path = safe_path(UPLOAD_DIR, record["name"])
    if not real_file(UPLOAD_DIR, record["name"]):
        return fail("文件已不存在，请重新上传", 404)
    return FileResponse(path, filename=record["name"], media_type=record.get("mimeType") or "application/octet-stream")


@router.put("/{file_id}/rename")
def rename_file(request: Request, file_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    record = _find(file_id)
    if not record:
        return fail("文件不存在", 404)
    raw_name = str(payload.get("name") or "").strip()
    if not raw_name:
        return fail("请输入新的文件名")
    with mutation(request):
        old_name = record["name"]
        _apply_rename(request, record, raw_name)
        add_operation_log(
            user.get("username", ""), "文件管理", "重命名文件",
            f"{old_name} -> {record['name']}", "PUT", f"/api/files/{file_id}/rename", request=request,
        )
        return success(record, "重命名成功")


@router.post("/batch-rename")
def batch_rename(request: Request, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    raw_ids = payload.get("ids") or []
    if not isinstance(raw_ids, list) or len(raw_ids) > 100:
        return fail("文件 ID 必须为列表且最多 100 项")
    ids = list(dict.fromkeys(str(i) for i in raw_ids))
    if not ids:
        return fail("请选择要重命名的文件")
    records = []
    for fid in ids:
        record = _find(fid)
        if not record:
            return fail(f"文件不存在：{fid}", 404)
        records.append(record)
    mode = payload.get("mode") or "prefix"
    planned = []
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
            planned.append((record, f"{prefix}{seq}.{ext}" if ext else f"{prefix}{seq}"))
    elif mode == "replace":
        search = str(payload.get("search") or "")
        if not search:
            return fail("请输入要查找的内容")
        replacement = str(payload.get("replace") or "")
        for record in records:
            new_name = record["name"].replace(search, replacement)
            if new_name and new_name != record["name"]:
                planned.append((record, new_name))
    else:
        return fail("不支持的重命名方式")
    with mutation(request):
        # Validate every source, even no-op replacements, before touching disk.
        for record in records:
            safe_path(UPLOAD_DIR, record["name"])
            if not real_file(UPLOAD_DIR, record["name"]):
                raise HTTPException(404, "文件已不存在，不能重命名")
        updated = []
        for record, new_name in planned:
            _apply_rename(request, record, new_name)
            updated.append(record)
        add_operation_log(
            user.get("username", ""), "文件管理", "批量重命名文件",
            f"mode={mode}，共 {len(updated)} 个文件", "POST", "/api/files/batch-rename", request=request,
        )
        return success({"count": len(updated), "list": updated}, f"成功重命名 {len(updated)} 个文件")


@router.delete("/{file_id}")
def delete_file(request: Request, file_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, f in enumerate(db.files) if f["id"] == file_id), -1)
    if idx == -1:
        return fail("文件不存在", 404)
    with mutation(request):
        record = db.files[idx]
        path = safe_path(UPLOAD_DIR, record["name"])
        if path.exists():
            if not real_file(UPLOAD_DIR, record["name"]):
                raise HTTPException(400, "文件路径不是普通文件")
            backup_file(request, path)
        db.files.pop(idx)
        add_operation_log(
            user.get("username", ""), "文件管理", "删除文件",
            record["name"], "DELETE", f"/api/files/{file_id}", request=request,
        )
        return success(None, "删除文件成功")
