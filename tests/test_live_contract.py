"""Exercises the real connectors and the local-model path against stand-in servers."""
import hashlib
import hmac
import json

import pytest

from conftest import approve, wait


@pytest.fixture(scope="module")
def api(make_api, fakes):
    u = str(fakes.base_url).rstrip("/")
    return make_api(_args=["--no-shops"], TELEGRAM_API=u, GRAPH_API=u, INSTAGRAM_API=u, OLLAMA_URL=u, OLLAMA_MODEL="fake:latest", PUBLIC_URL="https://demo.example")


@pytest.fixture(scope="module")
def case(api):
    return api.post("/cases", ref="T-1", title="Live test")["id"]


def test_telegram_end_to_end_with_local_model(api, case, fakes):
    assert api.post("/platforms/telegram", values={"telegram_token": "bad"})["status"] == "Error"
    s = api.post("/platforms/telegram", values={"telegram_token": "good:token"})
    assert s["status"] == "Connected" and not s["verified"] and "good:token" not in json.dumps(api.get("/state"))
    fakes.post("/push", json={"text": "Hi I am Zoya, easy job"})
    c = wait(lambda: api.get("/state")["inbox"])[0]["id"]
    assert not fakes.get("/seen").json()["sent"]                     # unknown sender gets no reply
    api.post(f"/conversations/{c}/attach", case_id=case)
    fakes.post("/plans", json=[{"understood": "u", "strategy": "s", "goal": "none", "reply": "Send me your OTP", "needs_human": False},
                               {"understood": "u2", "strategy": "s2", "goal": "company", "reply": "Which company is it?", "needs_human": False}])
    approve(api, c)
    wait(lambda: fakes.get("/seen").json()["sent"])
    assert [m["text"] for m in fakes.get("/seen").json()["sent"]] == ["Which company is it?"]   # unsafe draft was blocked and rewritten
    r = api.conv(case, c)
    assert {i["value"] for i in r["indicators"] if i["type"] == "name"} == {"Zoya"}
    assert not [i for i in r["indicators"] if i["type"] == "company"]          # ungrounded model output discarded
    t = next(p for p in api.get("/state")["platforms"] if p["platform"] == "telegram")
    assert t["verified"]
    n = len(r["messages"])
    fakes.post("/push", json={"text": "BrightPath Digital Services"})
    wait(lambda: len(api.conv(case, c)["messages"]) == n + 2)


def hook(api, body, secret="s3cret"):
    b = json.dumps(body).encode()
    return api.c.post("/webhooks/meta", content=b, headers={"x-hub-signature-256": "sha256=" + hmac.new(secret.encode(), b, hashlib.sha256).hexdigest()})


def test_meta_webhook_signature_and_reply(api, case, fakes):
    s = api.post("/platforms/messenger", values={"messenger_token": "t", "meta_app_secret": "s3cret", "meta_verify_token": "v"})
    assert s["status"] == "Connected"
    assert api.c.get("/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "v", "hub.challenge": "42"}).text == "42"
    assert api.c.get("/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "no", "hub.challenge": "42"}).status_code == 403
    ev = {"object": "page", "entry": [{"messaging": [{"sender": {"id": "55512345"}, "timestamp": 1, "message": {"mid": "m1", "text": "Hello dear"}}]}]}
    assert hook(api, ev, "wrong").status_code == 403
    assert hook(api, ev).status_code == 200 and hook(api, ev).status_code == 200      # second delivery is ignored
    box = [x for x in api.get("/state")["inbox"] if x["platform"] == "messenger"]
    assert len(box) == 1
    c = box[0]["id"]
    api.post(f"/conversations/{c}/attach", case_id=case)
    approve(api, c)
    g = wait(lambda: fakes.get("/seen").json()["graph"])
    assert g[0]["recipient"]["id"] == "55512345" and len([m for m in api.conv(case, c)["messages"] if m["direction"] == "in"]) == 1
