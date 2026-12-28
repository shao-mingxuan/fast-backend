import importlib.util
from pathlib import Path

import pytest
import httpx

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analyze_data.py"
spec = importlib.util.spec_from_file_location("analyze_data", SCRIPT)
analytics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analytics)


def test_metrics_and_exports(tmp_path):
    data = {"orders": [
        {"id": "1", "status": "paid", "totalAmount": "100", "createdAt": "2026-12-25", "channel": "APP"},
        {"id": "2", "status": "refunded", "totalAmount": 30, "createdAt": "2026-12-25"},
        {"id": "3", "status": "pending", "totalAmount": "bad", "createdAt": "bad"},
    ], "products": [{"name": "测试商品", "stock": 2, "warningStock": 5, "sales": 10}],
        "files": [{"size": "12"}]}
    metrics = analytics.analyze(data, tmp_path)
    assert metrics["retainedOrderAmount"] == 100
    assert metrics["refundedOrderCount"] == 1
    assert metrics["invalidOrderAmountCount"] == 1
    assert metrics["invalidOrderDateCount"] == 1
    assert metrics["lowStockCount"] == 1
    assert metrics["fileBytes"] == 12
    assert (tmp_path / "dashboard.png").stat().st_size > 0
    assert (tmp_path / "dashboard.pdf").stat().st_size > 0
    assert (tmp_path / "summary.json").is_file()
    assert (tmp_path / "daily_amount.csv").is_file()
    with pytest.raises(ValueError, match="非空"):
        analytics.analyze(data, tmp_path)


def test_empty_dataset(tmp_path):
    metrics = analytics.analyze({}, tmp_path)
    assert metrics["orderCount"] == 0
    assert metrics["averageRetainedOrderAmount"] == 0
    assert (tmp_path / "dashboard.png").is_file()


def test_api_pagination(monkeypatch):
    calls = []
    real_client = httpx.Client

    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"success": True, "data": {"token": "test-token"}})
        assert request.headers["Authorization"] == "Bearer test-token"
        page = int(request.url.params["current"])
        return httpx.Response(200, json={"success": True, "data": {
            "list": [{"id": str(page)}], "total": 2}})

    monkeypatch.setattr(analytics.httpx, "Client", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(handler)))
    data = analytics.fetch_data("http://localhost:3001", "admin", "admin")
    assert len(calls) == 11
    assert all(len(rows) == 2 for rows in data.values())
