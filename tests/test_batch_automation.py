"""
批量上传并自动发送邮件自动化脚本（scripts/batch_upload_email.py）的端到端测试

脚本会真实上传文件并生成模拟邮件记录，测试结束后按唯一标识清理数据。
"""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import httpx

BASE_URL = os.getenv("SMOKE_BASE_URL", "http://localhost:3001").rstrip("/")
USERNAME = os.getenv("SMOKE_USERNAME", "admin")
PASSWORD = os.getenv("SMOKE_PASSWORD", "admin")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "batch_upload_email.py"


def _cleanup(tag: str) -> None:
    with httpx.Client(base_url=f"{BASE_URL}/api", timeout=60.0) as client:
        login = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['data']['token']}"
        files = client.get("/files", params={"name": tag, "pageSize": 100}).json()
        for item in files.get("data", {}).get("list", []):
            client.delete(f"/files/{item['id']}")
        emails = client.get("/emails", params={"keyword": tag, "pageSize": 100}).json()
        for item in emails.get("data", {}).get("list", []):
            client.delete(f"/emails/{item['id']}")


def _run_script(tmp_path: Path, tag: str, extra_args: list) -> dict:
    (tmp_path / f"auto_{tag}_a.txt").write_text("first content", encoding="utf-8")
    (tmp_path / f"auto_{tag}_b.txt").write_text("second content", encoding="utf-8")
    cmd = [
        sys.executable,
        str(SCRIPT),
        "--dir", str(tmp_path),
        "--to", f"batch_{tag}_a@example.com, batch_{tag}_b@example.com",
        "--subject", f"自动化批量发送 {tag}",
        "--content", "附件为自动上传的文件。",
        "--base-url", BASE_URL,
        "--username", USERNAME,
        "--password", PASSWORD,
        "--json",
        *extra_args,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, f"script failed: {proc.stderr}"
    return json.loads(proc.stdout)


def test_batch_upload_email_script(tmp_path):
    tag = uuid.uuid4().hex[:8]
    try:
        summary = _run_script(tmp_path, tag, ["--prefix", f"uploaded_{tag}_", "--start", "1", "--padding", "2"])
        assert summary["uploadedCount"] == 2
        assert [f["name"] for f in summary["uploadedFiles"]] == [
            f"uploaded_{tag}_01.txt",
            f"uploaded_{tag}_02.txt",
        ]
        # 默认一封邮件全量附件，2 个收件人 => 2 条记录
        assert summary["emailCount"] == 2
        assert len(summary["emailIds"]) == 2

        with httpx.Client(base_url=f"{BASE_URL}/api", timeout=60.0) as client:
            login = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
            client.headers["Authorization"] = f"Bearer {login.json()['data']['token']}"
            detail = client.get(f"/emails/{summary['emailIds'][0]}").json()
            assert detail["code"] == 200
            assert detail["data"]["attachmentNames"] == [
                f"uploaded_{tag}_01.txt",
                f"uploaded_{tag}_02.txt",
            ]
    finally:
        _cleanup(tag)


def test_batch_upload_email_script_per_file(tmp_path):
    tag = uuid.uuid4().hex[:8]
    try:
        summary = _run_script(tmp_path, tag, ["--per-file"])
        assert summary["uploadedCount"] == 2
        # 每个文件单独一封邮件，2 个文件 × 2 个收件人 => 4 条记录
        assert summary["emailCount"] == 4
        names = {item["name"] for item in summary["uploadedFiles"]}
        with httpx.Client(base_url=f"{BASE_URL}/api", timeout=60.0) as client:
            login = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
            client.headers["Authorization"] = f"Bearer {login.json()['data']['token']}"
            listed = client.get("/emails", params={"keyword": tag, "pageSize": 50}).json()
            subjects = [item["subject"] for item in listed["data"]["list"]]
            assert any(subject.endswith(f" - auto_{tag}_a.txt") for subject in subjects)
            assert any(subject.endswith(f" - auto_{tag}_b.txt") for subject in subjects)
            assert names == {f"auto_{tag}_a.txt", f"auto_{tag}_b.txt"}
    finally:
        _cleanup(tag)
