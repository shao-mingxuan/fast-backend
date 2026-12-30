import asyncio
import copy
import json
import logging
import tempfile
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.common.db import db
from app.common.permission_guard import check_permission
from app.common.persistence import db_persistence
from app.common.utils import fail

logger = logging.getLogger("uvicorn.error")


class RequestBodyLimitMiddleware:
    def __init__(self, app, json_limit=1024 * 1024, upload_limit=100 * 1024 * 1024, receive_timeout=30):
        self.app = app
        self.json_limit = json_limit
        self.upload_limit = upload_limit
        self.receive_timeout = receive_timeout

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}:
            return await self.app(scope, receive, send)
        limit = self.upload_limit if scope["path"] == "/api/files/upload" else self.json_limit
        headers = dict(scope.get("headers", []))

        async def reject(status, message):
            response = JSONResponse(status_code=status, content=fail(message, status), headers={"X-Request-ID": uuid.uuid4().hex})
            logger.warning("method=%s path=%s status=%s body_rejected", scope["method"], scope["path"], status)
            await response(scope, receive, send)

        try:
            declared = int(headers.get(b"content-length", b"0"))
            if declared < 0:
                raise ValueError
        except ValueError:
            return await reject(400, "Content-Length 无效")
        if declared > limit:
            return await reject(413, "请求内容超过大小限制")
        # 网络接收在数据锁外完成，上传溢出内存阈值后暂存磁盘，防止慢请求锁住整站。
        with tempfile.SpooledTemporaryFile(max_size=1024 * 1024) as body:
            received = 0
            try:
                async with asyncio.timeout(self.receive_timeout):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return await reject(400, "请求连接已断开")
                        chunk = message.get("body", b"")
                        received += len(chunk)
                        if received > limit:
                            return await reject(413, "请求内容超过大小限制")
                        await run_in_threadpool(body.write, chunk)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                return await reject(408, "请求内容接收超时")
            body.seek(0)
            complete = False

            async def replay():
                nonlocal complete
                if complete:
                    return await receive()
                chunk = await run_in_threadpool(body.read, 1024 * 1024)
                complete = body.tell() >= received
                return {"type": "http.request", "body": chunk, "more_body": not complete}

            return await self.app(scope, replay, send)


def _rollback(request: Request, snapshot: dict) -> bool:
    restored = True
    for action in reversed(request.state.rollback_actions):
        try:
            action()
        except Exception:
            restored = False
            logger.error("request_id=%s file_rollback_failed", request.state.request_id)
    db.__dict__.clear()
    db.__dict__.update(snapshot)
    return restored


async def guard_request(request: Request, call_next):
    request.state.request_id = uuid.uuid4().hex
    request.state.rollback_actions = []
    request.state.commit_actions = []
    started = time.perf_counter()
    response = None
    business_code = None
    if not hasattr(request.app.state, "data_lock"):
        request.app.state.data_lock = asyncio.Lock()
    try:
        if request.url.path in {"/api/health", "/api/health/ready"}:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request.state.request_id
            return response
        # 内存工作集不能暴露未提交数据；此锁只保障单进程，不能替代数据库事务架构。
        async with request.app.state.data_lock:
            denied = check_permission(request.method, request.url.path, request.headers.get("authorization"))
            if denied:
                response = JSONResponse(status_code=200, content=fail(denied, 403))
                business_code = 403
            else:
                writing = request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/")
                snapshot = copy.deepcopy(db.__dict__) if writing else None
                try:
                    response = await call_next(request)
                    if writing and "application/json" in response.headers.get("content-type", ""):
                        body = b"".join([chunk async for chunk in response.body_iterator])
                        try:
                            payload = json.loads(body)
                            business_code = payload.get("code") if isinstance(payload, dict) else None
                        except (ValueError, TypeError):
                            business_code = None
                        response = Response(body, status_code=response.status_code, headers=dict(response.headers), background=response.background)
                    if writing:
                        failed = response.status_code >= 400 or (business_code is not None and business_code != 200)
                        if failed:
                            if not await run_in_threadpool(_rollback, request, snapshot):
                                response = JSONResponse(status_code=503, content=fail("文件恢复失败，请联系管理员核对存储", 503))
                        else:
                            try:
                                await run_in_threadpool(db_persistence.flush)
                            except Exception as exc:
                                restored = await run_in_threadpool(_rollback, request, snapshot)
                                logger.error("request_id=%s persistence_failed error=%s restored=%s", request.state.request_id, type(exc).__name__, restored)
                                message = "数据保存失败，操作已撤销，请稍后重试" if restored else "数据保存和文件恢复失败，请联系管理员"
                                response = JSONResponse(status_code=503, content=fail(message, 503))
                                business_code = 503
                            else:
                                for action in request.state.commit_actions:
                                    try:
                                        await run_in_threadpool(action)
                                    except Exception:
                                        logger.error("request_id=%s file_cleanup_failed", request.state.request_id)
                except Exception as exc:
                    if writing:
                        await run_in_threadpool(_rollback, request, snapshot)
                    logger.error("request_id=%s request_failed error=%s", request.state.request_id, type(exc).__name__)
                    response = JSONResponse(status_code=500, content=fail("操作失败，请稍后重试", 500))
                    business_code = 500
        response.headers["X-Request-ID"] = request.state.request_id
        return response
    finally:
        logger.info("request_id=%s method=%s path=%s status=%s code=%s duration_ms=%.2f", request.state.request_id, request.method, request.url.path, response.status_code if response else 500, business_code, (time.perf_counter() - started) * 1000)
