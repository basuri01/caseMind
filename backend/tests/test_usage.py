from datetime import datetime, timezone

import usage


def test_quota_day_uses_pacific_time():
    # 2026-12-18 05:00 UTC is still 2026-12-17 in Los Angeles.
    assert str(usage.quota_day(datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc))) == "2026-12-17"
    assert str(usage.quota_day(datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc))) == "2026-12-18"


def test_record_and_report_usage():
    before = {u["model"]: u for u in usage.usage_for_day()}
    usage.record_request("unit-test-model", "ok")
    usage.record_request("unit-test-model", "rate_limited")
    usage.record_request("unit-test-model", "error")
    after = {u["model"]: u for u in usage.usage_for_day()}["unit-test-model"]
    prev = before.get("unit-test-model", {"requests": 0, "rate_limited": 0, "errors": 0})
    assert after["requests"] - prev["requests"] == 3
    assert after["rate_limited"] - prev["rate_limited"] == 1
    assert after["errors"] - prev["errors"] == 1


def test_status_endpoint_shows_usage(client):
    usage.record_request("status-test-model", "ok")
    s = client.get("/system/status").json()
    assert {"gemini_model", "gemini_model_heavy", "usage_today", "quota_day", "gemini_cache_entries"} <= set(s)
    assert any(u["model"] == "status-test-model" and u["requests"] >= 1 for u in s["usage_today"])
