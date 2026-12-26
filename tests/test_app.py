import sqlite3
import time

import pytest

from conftest import approve, wait


@pytest.fixture(scope="module")
def api(make_api):
    return make_api(_args=["--no-shops"])


@pytest.fixture(scope="module")
def case(api):
    return api.post("/demo")["id"]


def cid(api, case, platform):
    return next(c["id"] for c in api.get(f"/cases/{case}")["conversations"] if c["platform"] == platform)


def test_nothing_happens_before_approval(api, case):
    c = cid(api, case, "telegram")
    assert api.c.post(f"/api/conversations/{c}/simulate", data={"text": "hi"}).status_code == 400
    assert api.conv(case, c)["status"] == "pending"


def test_adapts_and_catches_contradiction(api, case):
    c = cid(api, case, "telegram")
    approve(api, c)
    api.say(case, c, "Hello, you are selected for part time work from home job. Earn Rs 3000 daily")
    api.say(case, c, "My name is Rohan Mehta from BrightPath Digital Services. Our office is in Mumbai")
    r = api.say(case, c, "Actually server is down, my cousin Vikram handles payments. Contact him on +44 7700 900461")
    assert "Vikram" in r["messages"][-1]["text"]                    # reacts to the unexpected detail
    api.say(case, c, "Pay now registration fee Rs 499 to brightpath.pay@mimictest")
    r = api.say(case, c, "I am sitting in our Jaipur office. Fee is Rs 999")
    assert {x["field"] for x in r["contradictions"]} == {"location", "fee"}
    last = r["messages"][-1]["text"]
    assert ("Mumbai" in last and "Jaipur" in last) or ("499" in last and "999" in last)
    ids = {m["id"]: m["text"] for m in r["messages"]}
    for i in r["indicators"]:
        assert ids[i["msg_id"]][i["start"]:i["end"]] == i["value"]
    assert r["fraud"][0]["category"] == "Fake employment and recruitment"


def test_exact_match_across_platforms_and_intel(api, case):
    c = cid(api, case, "messenger")
    approve(api, c)
    api.say(case, c, "Booking amount Rs 999 to brightpath.pay@mimictest, no cash on delivery")
    rel = api.get(f"/cases/{case}")["relations"]
    assert any(r["kind"] == "exact" and r["basis"] == "brightpath.pay@mimictest" and r["peer_b"] and r["status"] == "pending" for r in rel)
    assert any(r["intel"] and r["intel"]["ref"] == "INTEL-0417" for r in rel)
    x = next(r for r in rel if r["peer_b"])
    api.post(f"/review/relations/{x['id']}", status="accepted", remarks="Checked both messages")
    assert next(r for r in api.get(f"/cases/{case}")["relations"] if r["id"] == x["id"])["status"] == "accepted"


def test_bot_question_stops_and_waits(api, case):
    c = cid(api, case, "telegram")
    api.say(case, c, "Are you a bot?", reply=False)
    a = wait(lambda: [a for a in api.get(f"/cases/{case}")["approvals"] if a["conv_id"] == c])[0]
    assert api.conv(case, c)["status"] == "paused"
    n = len(api.conv(case, c)["messages"])
    time.sleep(.3)
    api.post(f"/approvals/{a['id']}", text="Sorry, my son was using the phone.")
    m = api.conv(case, c)["messages"]
    assert len(m) == n + 1 and m[-1]["author"] == "investigator"
    api.post(f"/approvals/{a['id']}", ok=False, text="again")


def test_pause_takeover_resume_stop(api, case):
    c = cid(api, case, "telegram")
    n = len(api.say(case, c, "Hello? Reply fast, UPI other.id@mimictest", reply=False)["messages"])
    r = api.conv(case, c)
    assert len(r["messages"]) == n and any(i["value"] == "other.id@mimictest" for i in r["indicators"])   # analysed, not answered
    api.post(f"/conversations/{c}/control/takeover")
    api.post(f"/conversations/{c}/send", text="Give me a minute.")
    assert api.conv(case, c)["messages"][-1]["author"] == "investigator"
    api.post(f"/conversations/{c}/control/resume")
    api.post(f"/conversations/{c}/send", ok=False, text="not while AI is active")
    api.say(case, c, "Ok tell me")
    api.post(f"/conversations/{c}/control/stop")
    api.post(f"/conversations/{c}/control/resume", ok=False)


def test_turn_limit_and_scope_change(api, case):
    c = api.post(f"/cases/{case}/conversations", platform="x", mode="simulated", peer_name="limit")["id"]
    approve(api, c, max_turns=1)
    api.say(case, c, "Hello there friend")
    api.say(case, c, "Are you there", reply=False)
    assert api.conv(case, c)["status"] == "paused" and api.conv(case, c)["turns"] == 1


def test_honeytokens_need_scope_and_report_hits(api, case):
    c = cid(api, case, "messenger")
    api.post(f"/conversations/{c}/honeytoken/link", ok=False)
    approve(api, c, allow_honeytokens=True)
    a = api.post(f"/conversations/{c}/honeytoken/link")["value"]
    b = api.post(f"/conversations/{c}/honeytoken/link")["value"]
    assert a != b and api.c.get(a).status_code == 200
    t = api.conv(case, c)["honeytokens"]
    assert [x["state"] for x in t] == ["rotated", "active"] and t[0]["hits"] == 1


def test_attachment_is_hashed_and_read(api, case):
    import hashlib
    import io
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(im).text((20, 60), "Pay to shot.pay@mimictest", fill="black", font=ImageFont.load_default(48))
    b = io.BytesIO()
    im.save(b, "PNG")
    c = cid(api, case, "messenger")
    assert api.c.post(f"/api/conversations/{c}/simulate", data={"text": ""}, files={"file": ("a.png", b.getvalue(), "image/png")}).status_code == 200
    m = wait(lambda: [m for m in api.conv(case, c)["messages"] if m["attachment"] and m["derived"]])[0]
    assert m["attachment"]["sha256"] == hashlib.sha256(b.getvalue()).hexdigest()
    import shutil
    if shutil.which("tesseract"):
        wait(lambda: any(i["source"] == "ocr" and i["type"] == "upi" for i in api.conv(case, c)["indicators"]))


def test_exports_and_integrity(api, case):
    import hashlib
    for k in ("pdf", "csv", "xlsx", "json"):
        r = api.post(f"/cases/{case}/export/{k}")
        assert hashlib.sha256(api.c.get(f"/api/exports/{r['file']}").content).hexdigest() == r["sha256"]
    v = api.get("/verify")
    assert v["ok"] and v["messages"] > 10
    db = sqlite3.connect(api.data / "mimicnet.db")
    for q in ("UPDATE messages SET text='x'", "DELETE FROM messages", "UPDATE audit SET actor='x'"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(q)
    db.rollback()
    db.execute("DROP TRIGGER messages_no_UPDATE")
    db.execute("UPDATE messages SET text='tampered' WHERE id=(SELECT MIN(id) FROM messages)")
    db.commit()
    assert not api.get("/verify")["ok"]                              # tampering is detected even with the trigger removed


def test_access_control(api, case):
    import httpx
    assert httpx.get(f"{api.base}/api/cases/{case}").status_code == 401
    assert httpx.get(f"{api.base}/api/vault/..%2Fsecret.key").status_code in (401, 404)
    v = httpx.Client(base_url=api.base)
    v.post("/api/login", json={"code": api.codes()["viewer"]})
    assert v.get(f"/api/cases/{case}").status_code == 200 and v.post("/api/demo").status_code == 403


def test_platforms_are_honest_without_credentials(api):
    p = {x["platform"]: x for x in api.get("/state")["platforms"]}
    for k in ("telegram", "messenger", "instagram", "whatsapp", "x"):
        assert p[k]["status"] == "Pending Approval" and not p[k]["verified"]    # simulated traffic never counts as live
