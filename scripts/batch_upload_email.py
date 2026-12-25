"""
批量上传文件并自动发送邮件（模拟发送）的 Python 自动化脚本

流程：登录后端 -> 扫描目录批量上传文件 ->（可选）前缀编号批量重命名 -> 发送邮件（附件为已上传文件）

示例：
    .venv/bin/python scripts/batch_upload_email.py \
        --dir ./reports \
        --to a@example.com,b@example.com \
        --subject "月度报表" \
        --content "附件为本月报表，请查收。" \
        --prefix "report_"
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import httpx

DEFAULT_BASE_URL = os.getenv("SMOKE_BASE_URL") or "http://localhost:3001"
DEFAULT_USERNAME = os.getenv("SMOKE_USERNAME") or "admin"
DEFAULT_PASSWORD = os.getenv("SMOKE_PASSWORD") or "admin"
UPLOAD_CHUNK_SIZE = 20


def _check(body: Dict[str, Any], action: str) -> Any:
    if body.get("code") != 200 or not body.get("success"):
        raise RuntimeError(f"{action}失败：{body.get('message') or body}")
    return body.get("data")


def login(client: httpx.Client, username: str, password: str) -> str:
    res = client.post("/auth/login", json={"username": username, "password": password})
    res.raise_for_status()
    data = _check(res.json(), "登录")
    client.headers["Authorization"] = f"Bearer {data['token']}"
    return data["token"]


def collect_files(
    directories: List[Path], recursive: bool = False, exts: List[str] | None = None
) -> List[Path]:
    pattern = "**/*" if recursive else "*"
    exts = [e.lower().lstrip(".") for e in (exts or []) if e.strip()]
    files: List[Path] = []
    seen = set()
    for directory in directories:
        if not directory.is_dir():
            raise RuntimeError(f"目录不存在：{directory}")
        for path in sorted(directory.glob(pattern)):
            if not path.is_file():
                continue
            if exts and path.suffix.lower().lstrip(".") not in exts:
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            files.append(path)
    return files


def upload_files(client: httpx.Client, paths: List[Path]) -> List[Dict[str, Any]]:
    uploaded: List[Dict[str, Any]] = []
    for start in range(0, len(paths), UPLOAD_CHUNK_SIZE):
        chunk = paths[start:start + UPLOAD_CHUNK_SIZE]
        parts = [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in chunk]
        res = client.post("/files/upload", files=parts)
        res.raise_for_status()
        uploaded.extend(_check(res.json(), "上传文件"))
    return uploaded


def batch_rename(client: httpx.Client, ids: List[str], prefix: str, start: int, padding: int) -> List[Dict[str, Any]]:
    res = client.post("/files/batch-rename", json={
        "ids": ids,
        "mode": "prefix",
        "prefix": prefix,
        "start": start,
        "padding": padding,
    })
    res.raise_for_status()
    data = _check(res.json(), "批量重命名")
    return data["list"]


def send_emails(
    client: httpx.Client,
    recipients: List[str],
    subject: str,
    content: str,
    files: List[Dict[str, Any]],
    per_file: bool = False,
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    if per_file:
        for file_record in files:
            res = client.post("/emails/send", json={
                "to": recipients,
                "subject": f"{subject} - {file_record['name']}",
                "content": content,
                "attachmentIds": [file_record["id"]],
            })
            res.raise_for_status()
            records.extend(_check(res.json(), "发送邮件")["list"])
        return records

    res = client.post("/emails/send", json={
        "to": recipients,
        "subject": subject,
        "content": content,
        "attachmentIds": [f["id"] for f in files],
    })
    res.raise_for_status()
    records.extend(_check(res.json(), "发送邮件")["list"])
    return records


def parse_recipients(raw: str) -> List[str]:
    result: List[str] = []
    for item in raw.replace(";", ",").replace("，", ",").split(","):
        addr = item.strip()
        if addr and addr not in result:
            result.append(addr)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="批量上传文件并自动发送邮件（模拟发送）")
    parser.add_argument("--dir", required=True, nargs="+", help="待上传文件所在目录，可同时传多个目录")
    parser.add_argument("--to", required=True, help="收件人邮箱，多个用逗号分隔")
    parser.add_argument("--subject", default="批量文件自动发送", help="邮件主题（默认：批量文件自动发送）")
    parser.add_argument("--content", default="附件为自动上传的文件，请查收。", help="邮件正文")
    parser.add_argument("--prefix", default="", help="上传后按「前缀 + 序号」批量重命名（可选）")
    parser.add_argument("--start", type=int, default=1, help="批量重命名起始序号（默认 1）")
    parser.add_argument("--padding", type=int, default=2, help="批量重命名补零位数（默认 2）")
    parser.add_argument("--per-file", action="store_true", help="每个文件单独发送一封邮件（默认全部文件作为一封邮件的附件）")
    parser.add_argument("--recursive", action="store_true", help="递归扫描子目录")
    parser.add_argument("--ext", default="", help="仅上传指定扩展名，多个用逗号分隔，如 txt,pdf")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"后端地址（默认 {DEFAULT_BASE_URL}）")
    parser.add_argument("--username", default=DEFAULT_USERNAME, help="登录账号（默认 admin）")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="登录密码（默认 admin）")
    parser.add_argument("--timeout", type=float, default=60.0, help="请求超时秒数（默认 60）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    return parser


def run(args: argparse.Namespace) -> Dict[str, Any]:
    recipients = parse_recipients(args.to)
    if not recipients:
        raise RuntimeError("请通过 --to 指定至少一个收件人邮箱")

    directories = [Path(d).expanduser().resolve() for d in args.dir]
    exts = args.ext.split(",") if args.ext else []
    paths = collect_files(directories, recursive=args.recursive, exts=exts)
    if not paths:
        raise RuntimeError(f"目录 {'、'.join(str(d) for d in directories)} 下没有可上传的文件")

    base_url = args.base_url.rstrip("/")
    with httpx.Client(base_url=f"{base_url}/api", timeout=args.timeout) as client:
        login(client, args.username, args.password)
        uploaded = upload_files(client, paths)
        if args.prefix:
            uploaded = batch_rename(
                client,
                [f["id"] for f in uploaded],
                args.prefix,
                args.start,
                max(1, min(args.padding, 6)),
            )
        email_records = send_emails(
            client, recipients, args.subject, args.content, uploaded, per_file=args.per_file
        )

    summary = {
        "baseUrl": base_url,
        "directories": [str(d) for d in directories],
        "uploadedCount": len(uploaded),
        "uploadedFiles": [{"id": f["id"], "name": f["name"], "size": f["size"]} for f in uploaded],
        "renamed": bool(args.prefix),
        "emailCount": len(email_records),
        "emailIds": [e["id"] for e in email_records],
        "recipients": recipients,
    }
    return summary


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = run(args)
    except (RuntimeError, httpx.HTTPError) as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    print(f"后端：{summary['baseUrl']}")
    print(f"上传成功：{summary['uploadedCount']} 个文件")
    for item in summary["uploadedFiles"]:
        print(f"  - {item['name']}（{item['size']} B，ID {item['id']}）")
    if summary["renamed"]:
        print(f"已完成批量重命名：前缀 {args.prefix}，起始 {args.start}，补零 {args.padding} 位")
    print(f"模拟发送邮件：{summary['emailCount']} 条记录（收件人 {len(summary['recipients'])} 位）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
