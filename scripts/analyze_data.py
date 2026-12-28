"""业务数据分析：Pandas 汇总，Matplotlib 输出 PNG/PDF，另导出 CSV 与指标 JSON。

本地接口：.venv/bin/python scripts/analyze_data.py --output /tmp/nexus-analysis
离线数据：.venv/bin/python scripts/analyze_data.py --input snapshot.json --output /tmp/nexus-offline
接口模式登录会记录登录日志，后续仅执行 GET 请求；不自动上传报告或发送邮件。
"""

import argparse
import json
import os
from pathlib import Path

import httpx
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import pandas as pd

RESOURCES = {"orders": "/orders", "products": "/products", "members": "/members",
             "files": "/files", "emails": "/emails"}
RETAINED_STATUSES = {"paid", "shipped", "completed", "refunding"}


def fetch_data(base_url, username, password):
    with httpx.Client(base_url=base_url.rstrip("/") + "/api/", timeout=60) as client:
        response = client.post("auth/login", json={"username": username, "password": password})
        response.raise_for_status()
        body = response.json()
        if not body.get("success"):
            raise ValueError("登录失败：" + body.get("message", "未知错误"))
        client.headers["Authorization"] = "Bearer " + body["data"]["token"]
        result = {}
        for key, endpoint in RESOURCES.items():
            records = []
            page = 1
            while True:
                response = client.get(endpoint.lstrip("/"), params={"current": page, "pageSize": 100})
                response.raise_for_status()
                body = response.json()
                if not body.get("success"):
                    raise ValueError(f"读取 {key} 失败：{body.get('message')}")
                data = body["data"]
                rows = data["list"]
                records.extend(rows)
                if len(records) >= data["total"]:
                    break
                if not rows:
                    raise ValueError(f"{key} 分页数据不完整")
                page += 1
            result[key] = records
        return result


def frame(records, columns):
    return pd.DataFrame(records).reindex(columns=columns)


def summarize(data):
    orders = frame(data.get("orders", []), ["id", "status", "totalAmount", "createdAt", "channel"])
    orders["totalAmount"] = pd.to_numeric(orders["totalAmount"], errors="coerce")
    orders["createdAt"] = pd.to_datetime(orders["createdAt"], errors="coerce")
    retained = orders.loc[orders["status"].isin(RETAINED_STATUSES)]
    daily = retained.groupby(retained["createdAt"].dt.date)["totalAmount"].sum().to_frame("amount")
    daily.index.name = "date"
    status = orders["status"].fillna("unknown").value_counts().to_frame("count")
    channel = retained.groupby("channel", dropna=False)["totalAmount"].sum().to_frame("amount")
    products = frame(data.get("products", []), ["name", "stock", "warningStock", "sales"])
    for column in ["stock", "warningStock", "sales"]:
        products[column] = pd.to_numeric(products[column], errors="coerce")
    low_stock = products.loc[products["stock"] <= products["warningStock"].fillna(20)]
    top_products = products.sort_values("sales", ascending=False).head(10)
    members = frame(data.get("members", []), ["memberLevel"])
    levels = members["memberLevel"].fillna("unknown").value_counts().to_frame("count")
    emails = frame(data.get("emails", []), ["status"])
    email_status = emails["status"].fillna("unknown").value_counts().to_frame("count")
    files = frame(data.get("files", []), ["size"])
    files["size"] = pd.to_numeric(files["size"], errors="coerce")
    metrics = {
        "orderCount": len(orders),
        "retainedOrderAmount": round(float(retained["totalAmount"].sum()), 2),
        "retainedOrderCount": len(retained),
        "averageRetainedOrderAmount": round(float(retained["totalAmount"].mean()), 2) if retained["totalAmount"].notna().any() else 0,
        "refundedOrderCount": int(orders["status"].eq("refunded").sum()),
        "invalidOrderAmountCount": int(orders["totalAmount"].isna().sum()),
        "invalidOrderDateCount": int(orders["createdAt"].isna().sum()),
        "productCount": len(products), "lowStockCount": len(low_stock),
        "memberCount": len(members), "fileCount": len(files),
        "fileBytes": int(files["size"].sum()), "emailCount": len(emails),
    }
    return metrics, {"daily_amount": daily, "order_status": status, "channel_amount": channel,
                     "top_products": top_products, "low_stock": low_stock,
                     "member_levels": levels, "email_status": email_status}


def render(tables, target):
    available = {font.name for font in font_manager.fontManager.ttflist}
    for name in ["PingFang SC", "Heiti TC", "Noto Sans CJK SC", "SimHei"]:
        if name in available:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(3, 2, figsize=(16, 15), constrained_layout=True)
    charts = [("daily_amount", "amount", "Order amount by creation date", "line"),
              ("order_status", "count", "Order status", "bar"),
              ("channel_amount", "amount", "Order amount by channel", "bar"),
              ("top_products", "sales", "Top 10 products (cumulative sales)", "barh"),
              ("member_levels", "count", "Member levels", "bar"),
              ("email_status", "count", "Simulated email status", "bar")]
    for ax, (key, column, title, kind) in zip(axes.flat, charts):
        table = tables[key]
        if key == "top_products":
            table = table.set_index("name")
        if table.empty or not table[column].notna().any():
            ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
        else:
            table[column].plot(ax=ax, kind=kind, color="#3978c6")
        ax.set_title(title)
        ax.set_xlabel("")
        ax.tick_params(axis="x", labelrotation=35)
    fig.savefig(target / "dashboard.png", dpi=160)
    fig.savefig(target / "dashboard.pdf")
    plt.close(fig)


def analyze(data, output):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("输出目录非空，请指定新的 --output 目录，避免覆盖已有报告")
    metrics, tables = summarize(data)
    report = {"metrics": metrics, "definitions": {
        "retainedOrderAmount": "paid/shipped/completed/refunding 状态订单的 totalAmount 合计；不含 pending/cancelled/refunded，不是财务净收入，未扣除部分退款。",
        "daily_amount": "按订单创建日期而非支付日期汇总；日期无效的记录不进入趋势图。",
        "top_products": "商品当前累计 sales 字段，不是时间区间销量。",
        "emails": "模拟邮件记录，不代表真实投递成功。",
        "snapshot": "API 分页顺序读取，期间业务变动可能导致跨集合不一致。"}}
    (output / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, table in tables.items():
        table.to_csv(output / f"{name}.csv", encoding="utf-8-sig")
    render(tables, output)
    return metrics


def main():
    parser = argparse.ArgumentParser(description="Pandas + Matplotlib 电商业务数据分析")
    parser.add_argument("--base-url", default="http://localhost:3001")
    parser.add_argument("--username", default=os.getenv("SMOKE_USERNAME", "admin"))
    parser.add_argument("--password", default=os.getenv("SMOKE_PASSWORD", "admin"))
    parser.add_argument("--input", type=Path, help="离线 JSON，包含 orders/products/members/files/emails 数组")
    parser.add_argument("--output", type=Path, required=True, help="新的报告输出目录")
    args = parser.parse_args()
    try:
        if args.output.exists() and any(args.output.iterdir()):
            raise ValueError("输出目录非空，请选择新的目录")
        data = json.loads(args.input.read_text(encoding="utf-8")) if args.input else fetch_data(args.base_url, args.username, args.password)
        metrics = analyze(data, args.output)
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        print(f"报告已生成：{args.output.resolve()}")
    except (ValueError, OSError, httpx.HTTPError) as exc:
        parser.exit(1, f"分析失败：{exc}\n")


if __name__ == "__main__":
    main()
