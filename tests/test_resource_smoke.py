"""
文件管理 / 邮件通知批量操作冒烟测试

针对本地服务（默认 http://localhost:3001）执行：
    .venv/bin/pytest tests

针对已部署服务执行：
    SMOKE_BASE_URL=https://fast-backend-qy21.onrender.com .venv/bin/pytest tests

用例会真实上传文件、批量重命名、模拟发送邮件，结束后自动删除测试数据。
"""

import os
import uuid

import httpx
import pytest

BASE_URL = os.getenv("SMOKE_BASE_URL", "http://localhost:3001").rstrip("/")
USERNAME = os.getenv("SMOKE_USERNAME", "admin")
PASSWORD = os.getenv("SMOKE_PASSWORD", "admin")


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=f"{BASE_URL}/api", timeout=60.0) as client:
        login = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
        token = login.json()["data"]["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        yield client


def test_file_upload_batch_rename_and_download(client):
    tag = uuid.uuid4().hex[:8]
    name_a = f"smoke_{tag}_a.txt"
    name_b = f"smoke_{tag}_b.txt"
    file_ids = []

    try:
        upload = client.post(
            "/files/upload",
            files=[
                ("files", (name_a, b"first file content", "text/plain")),
                ("files", (name_b, b"second file content", "text/plain")),
            ],
        )
        body = upload.json()
        assert body["code"] == 200
        assert len(body["data"]) == 2
        file_ids = [item["id"] for item in body["data"]]
        assert {item["name"] for item in body["data"]} == {name_a, name_b}

        # 批量前缀编号重命名
        prefix = f"smoke_{tag}_"
        batch = client.post("/files/batch-rename", json={
            "ids": file_ids,
            "mode": "prefix",
            "prefix": prefix,
            "start": 1,
            "padding": 2,
        })
        batch_body = batch.json()
        assert batch_body["code"] == 200
        assert batch_body["data"]["count"] == 2
        renamed = [item["name"] for item in batch_body["data"]["list"]]
        assert renamed == [f"{prefix}01.txt", f"{prefix}02.txt"]

        # 批量查找替换重命名
        replace = client.post("/files/batch-rename", json={
            "ids": file_ids,
            "mode": "replace",
            "search": prefix,
            "replace": f"{prefix}r_",
        })
        replace_body = replace.json()
        assert replace_body["code"] == 200
        assert [item["name"] for item in replace_body["data"]["list"]] == [
            f"{prefix}r_01.txt",
            f"{prefix}r_02.txt",
        ]

        # 单文件重命名（不带扩展名时沿用原扩展名）
        single = client.put(f"/files/{file_ids[1]}/rename", json={"name": f"smoke_{tag}_renamed"})
        single_body = single.json()
        assert single_body["code"] == 200
        assert single_body["data"]["name"] == f"smoke_{tag}_renamed.txt"

        # 下载重命名后的文件，内容应与原上传一致
        download = client.get(f"/files/{file_ids[0]}/download")
        assert download.status_code == 200
        assert download.content == b"first file content"

        # 列表按名称可检索到两个文件
        listing = client.get("/files", params={"name": f"smoke_{tag}_", "pageSize": 50}).json()
        assert listing["code"] == 200
        assert {item["name"] for item in listing["data"]["list"]} == {
            f"{prefix}r_01.txt",
            f"smoke_{tag}_renamed.txt",
        }
    finally:
        for fid in file_ids:
            client.delete(f"/files/{fid}")


def test_email_batch_send_with_attachment(client):
    tag = uuid.uuid4().hex[:8]
    subject = f"冒烟测试邮件 {tag}"
    recipients = [f"smoke_{tag}_a@example.com", f"smoke_{tag}_b@example.com"]
    file_id = None
    email_ids = []

    try:
        upload = client.post(
            "/files/upload",
            files=[("files", (f"smoke_attachment_{tag}.txt", b"attachment body", "text/plain"))],
        )
        upload_body = upload.json()
        assert upload_body["code"] == 200
        attachment = upload_body["data"][0]
        file_id = attachment["id"]

        # 非法邮箱应被拒绝
        invalid = client.post("/emails/send", json={"to": "not-an-email", "subject": subject, "content": "x"})
        assert invalid.status_code == 422
        assert invalid.json()["code"] == 422

        send = client.post("/emails/send", json={
            "to": recipients,
            "subject": subject,
            "content": "这是自动化冒烟测试发送的模拟邮件。",
            "attachmentIds": [file_id],
        })
        body = send.json()
        assert body["code"] == 200
        assert body["data"]["count"] == 2
        records = body["data"]["list"]
        email_ids = [item["id"] for item in records]
        assert [item["to"] for item in records] == recipients
        assert all(item["attachmentNames"] == [attachment["name"]] for item in records)
        assert all(item["status"] == "sent" for item in records)

        # 按关键字可检索到两封邮件
        listing = client.get("/emails", params={"keyword": tag, "pageSize": 50}).json()
        assert listing["code"] == 200
        assert listing["data"]["total"] == 2
        assert {item["to"] for item in listing["data"]["list"]} == set(recipients)
    finally:
        for eid in email_ids:
            client.delete(f"/emails/{eid}")
        if file_id:
            client.delete(f"/files/{file_id}")
