"""The browser agent against both test stores, in both layouts."""
import httpx
import pytest

from conftest import approve, wait


@pytest.fixture(scope="module")
def api(make_api):
    return make_api()


@pytest.fixture(scope="module")
def case(api):
    return api.post("/cases", ref="W-1", title="Stores")["id"]


@pytest.mark.parametrize("url,alt", [("http://127.0.0.1:8101/", 0), ("http://127.0.0.1:8102/", 0), ("http://127.0.0.1:8101/", 1), ("http://127.0.0.1:8102/", 1)])
def test_store_conversation(api, case, url, alt):
    httpx.post(url + "reset")
    if alt:
        httpx.post(url + "layout")
    c = api.post(f"/cases/{case}/conversations", platform="ecommerce", url=url, opening="Hello, is this available? How do I pay?")["id"]
    approve(api, c)
    r = wait(lambda: (lambda x: x if len([m for m in x["messages"] if m["direction"] == "in"]) >= 3 and any(i["type"] == "upi" for i in x["indicators"]) else None)(api.conv(case, c)), 60)
    assert any(i["type"] == "upi" for i in r["indicators"])
    texts = [m["text"] for m in r["messages"] if m["direction"] == "in"]
    log = [m for m in r["messages"] if m["delivery"] == "failed"]
    assert len(texts) == len({m["platform_msg_id"] for m in r["messages"] if m["direction"] == "in"}) and not log
    assert any("where to write" in x["action"] and x["reasoning"] for x in r["captures"])
    api.post(f"/conversations/{c}/control/stop")
    if alt:
        httpx.post(url + "layout")


def test_stops_at_captcha(api, case):
    c = api.post(f"/cases/{case}/conversations", platform="ecommerce", url="http://127.0.0.1:8101/members")["id"]
    approve(api, c)
    r = wait(lambda: (lambda x: x if x["status"] == "failed" else None)(api.conv(case, c)))
    assert "CAPTCHA" in r["status_reason"] and r["messages"][-1]["delivery"] == "failed"


def test_unlisted_site_refused(api, case):
    api.post(f"/cases/{case}/conversations", ok=False, platform="ecommerce", url="https://example.com/")
