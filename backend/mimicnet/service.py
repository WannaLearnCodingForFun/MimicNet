"""Engagement service: the only place that changes conversation state or sends anything."""
import asyncio
import json
import secrets

from langgraph.types import Command

from . import config, media
from .agents import build
from .connectors.base import SendError
from .connectors.meta import Instagram, Messenger, WhatsApp
from .connectors.telegram import Telegram
from .connectors.web import Web
from .connectors.x import X
from .db import DB, now
from .llm import LLM
from .persona import GOAL_TYPES, GOALS
from .security import Security


class Bad(Exception):
    """A request the investigator can correct."""


class Service:
    def __init__(self):
        self.db, self.llm = DB(), LLM()
        self.sec = Security(self.db)
        self.connectors = {c.name: c(self) for c in (Telegram, Messenger, Instagram, WhatsApp, X, Web)}
        self.listeners, self.locks, self.tasks, self.graph = set(), {}, set(), None

    async def open(self, checkpointer):
        self.graph = build(self, checkpointer)
        for c in self.db.all("SELECT id FROM conversations WHERE platform='ecommerce' AND status IN ('active','paused','manual')"):
            self.set_status(c["id"], "failed", "The server restarted, which ended the browser session.", "system")
        await asyncio.gather(*(c.connect() for c in self.connectors.values()))

    async def close(self):
        for c in self.connectors.values():
            await c.close()

    # --- small helpers -----------------------------------------------------
    def notify(self, conv_id=0):
        for q in list(self.listeners):
            if q.qsize() < 50:
                q.put_nowait(conv_id or 0)

    def conv(self, cid):
        c = self.db.one("SELECT * FROM conversations WHERE id=?", cid)
        if not c:
            raise Bad("That conversation does not exist.")
        c["goals"] = json.loads(c["goals"] or "[]")
        return c

    def alert(self, cid, msg_id, level, text):
        self.db.insert("alerts", conv_id=cid, msg_id=msg_id, level=level, text=text, ts=now())
        self.notify(cid)

    def turns(self, cid):
        return self.db.one("SELECT COUNT(*) n FROM messages WHERE conv_id=? AND author='ai'", cid)["n"]

    def known(self, cid):
        return {r["normalized"] for r in self.db.all("SELECT normalized FROM indicators WHERE conv_id=?", cid)}

    def tokens(self, cid):
        return {r["value"] for r in self.db.all("SELECT value FROM honeytokens WHERE conv_id=? AND state='active'", cid)}

    def set_status(self, cid, status, reason, actor):
        self.db.run("UPDATE conversations SET status=?, status_reason=? WHERE id=?", status, reason, cid)
        self.db.audit(actor, f"conversation {status}", f"conversation {cid}", {"reason": reason})
        self.notify(cid)

    def fail(self, cid, reason):
        self.set_status(cid, "failed", reason, "system")
        self.alert(cid, None, "stop", reason)

    def bump(self, platform, field):
        self.db.run("INSERT OR IGNORE INTO platform_state(platform) VALUES(?)", platform)
        self.db.run(f"UPDATE platform_state SET {field}={field}+1 WHERE platform=?", platform)

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return t

    # --- cases and engagements ----------------------------------------------
    def create_case(self, actor, **k):
        if not k["ref"].strip() or not k["title"].strip():
            raise Bad("A case needs a reference and a title.")
        if self.db.one("SELECT 1 FROM cases WHERE ref=?", k["ref"].strip()):
            raise Bad(f"Case {k['ref']} already exists.")
        cid = self.db.insert("cases", created_at=now(), created_by=actor, **k)
        self.db.audit(actor, "case created", k["ref"])
        self.notify()
        return cid

    def create_conv(self, actor, case_id, platform, mode, peer_name="", url="", opening="", objective="", scenario=None, goals=()):
        if not self.db.one("SELECT 1 FROM cases WHERE id=?", case_id):
            raise Bad("Choose a case first.")
        if platform not in self.connectors:
            raise Bad("Unknown platform.")
        if platform == "ecommerce":
            mode = "browser"
            if not Web.allowed(url):
                raise Bad("That address is not on the list of authorised test sites.")
            peer_name = peer_name or url
        elif mode not in ("live", "simulated"):
            raise Bad("Choose live or simulated.")
        cid = self.db.insert("conversations", case_id=case_id, platform=platform, mode=mode, account=self.connectors[platform].account if mode != "simulated" else "simulator",
                             peer_id="sim" if mode == "simulated" else None, peer_name=peer_name or "unknown", url=url, status="pending", opening=opening,
                             objective=objective, scenario=scenario, goals=list(goals), created_at=now())
        self.db.audit(actor, "engagement requested", f"conversation {cid}", {"platform": platform, "mode": mode, "peer": peer_name})
        self.notify(cid)
        return cid

    async def approve(self, actor, cid, objective, goals, max_turns, allow_honeytokens, opening):
        c = self.conv(cid)
        if c["status"] not in ("pending", "paused", "manual", "active"):
            raise Bad("This engagement has ended. Create a new one.")
        if not c["case_id"]:
            raise Bad("Attach this conversation to a case first.")
        goals = [g for g in goals if g in GOALS]
        if not objective.strip() or not goals:
            raise Bad("Write an objective and tick at least one detail the AI may ask about.")
        first = c["status"] == "pending"
        opening = opening.strip() or (c["opening"] or "")
        self.db.run("UPDATE conversations SET status='active', status_reason='', objective=?, goals=?, max_turns=?, allow_honeytokens=?, opening=?, approved_by=?, approved_at=? WHERE id=?",
                    objective.strip(), json.dumps(goals), max(1, min(int(max_turns), 60)), int(allow_honeytokens), opening.strip(), actor, now(), cid)
        self.db.audit(actor, "engagement approved" if first else "scope changed", f"conversation {cid}",
                      {"objective": objective, "may_ask": goals, "max_replies": max_turns, "honeytokens": bool(allow_honeytokens)})
        self.notify(cid)
        if first and c["platform"] == "ecommerce":
            self.spawn(self._start_web(cid))
        elif first:
            if opening.strip() and c["mode"] == "simulated":
                await self.send(cid, opening.strip(), "investigator")
            for m in self.db.all("SELECT * FROM messages WHERE conv_id=? AND direction='in' ORDER BY id", cid):
                self.spawn(self.process(cid, m["id"], m["text"]))

    async def _start_web(self, cid):
        c = self.conv(cid)
        opening = c["opening"] or "Hello, is this still available? I have a few questions before I order."
        try:
            pid = await self.connectors["ecommerce"].start(c, opening)
            self._sent(cid, opening, "investigator", pid)
        except SendError as e:
            mid = self.db.add_message(conv_id=cid, direction="out", author="investigator", text=opening)
            self.db.insert("delivery", msg_id=mid, status="failed", detail=str(e), ts=now())
            self.fail(cid, str(e))

    def attach(self, actor, cid, case_id):
        if not self.db.one("SELECT 1 FROM cases WHERE id=?", case_id):
            raise Bad("Choose a case first.")
        if self.conv(cid)["case_id"]:
            raise Bad("This conversation already belongs to a case.")
        self.db.run("UPDATE conversations SET case_id=? WHERE id=?", case_id, cid)
        self.db.audit(actor, "conversation attached to case", f"conversation {cid}", {"case_id": case_id})
        self.notify(cid)

    async def control(self, actor, cid, action):
        c = self.conv(cid)
        moves = {"pause": (("active", "manual"), "paused"), "resume": (("paused", "manual"), "active"),
                 "takeover": (("active", "paused"), "manual"), "stop": (("active", "paused", "manual", "pending"), "completed")}
        if action not in moves:
            raise Bad("Unknown action.")
        ok, to = moves[action]
        if c["status"] not in ok:
            raise Bad(f"You cannot {action} a conversation that is {c['status']}.")
        self.set_status(cid, to, {"pause": "Paused by the investigator.", "takeover": "The investigator is writing.", "stop": "Ended by the investigator.", "resume": ""}[action], actor)
        if action == "stop":
            self.db.run("UPDATE approvals SET status='expired' WHERE conv_id=? AND status='pending'", cid)
            if c["platform"] == "ecommerce":
                await self.connectors["ecommerce"].end(cid)
        if action == "resume":
            last = self.db.one("SELECT * FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT 1", cid)
            if last and last["direction"] == "in" and not self.db.one("SELECT 1 FROM approvals WHERE conv_id=? AND status='pending'", cid):
                self.spawn(self.process(cid, last["id"], last["text"], again=True))

    # --- incoming ------------------------------------------------------------
    async def incoming(self, platform, peer_id, peer_name, text, pmid, pts=None, blob=None, fname=None, kind=None, reference=None):
        c = self.db.one("SELECT * FROM conversations WHERE platform=? AND mode='live' AND peer_id=? AND status NOT IN ('completed','failed') ORDER BY id DESC LIMIT 1", platform, peer_id)
        if not c and self.db.one("SELECT 1 FROM messages m JOIN conversations c ON c.id=m.conv_id WHERE c.platform=? AND c.peer_id=? AND m.platform_msg_id=?", platform, peer_id, pmid):
            return
        if not c:
            c = self.db.one("SELECT * FROM conversations WHERE platform=? AND mode='live' AND peer_id IS NULL AND lower(peer_name)=lower(?) AND status IN ('pending','active') ORDER BY id DESC LIMIT 1", platform, peer_name)
            if c:
                self.db.run("UPDATE conversations SET peer_id=? WHERE id=?", peer_id, c["id"])
            else:   # unknown sender: record it and wait; no reply without a case and an approval
                cid = self.db.insert("conversations", platform=platform, mode="live", account=self.connectors[platform].account, peer_id=peer_id, peer_name=peer_name, status="pending", created_at=now())
                c = {"id": cid}
                self.alert(cid, None, "info", f"New message from {peer_name}. Attach it to a case and approve it to begin.")
        if await self.incoming_for(c["id"], text, pmid, pts, blob, fname, kind, reference):
            self.bump(platform, "received")

    async def incoming_for(self, cid, text, pmid=None, pts=None, blob=None, fname=None, kind=None, reference=None):
        att = media.store(blob, fname, kind) if blob else dict(kind=kind, name=fname or kind, reference=reference, note="Not downloaded") if kind else None
        mid = self.db.add_message(conv_id=cid, direction="in", author="account", text=text or "", platform_msg_id=pmid, platform_ts=pts, attachment=att)
        if not mid:
            return None   # the platform delivered it twice
        self.db.run("UPDATE approvals SET status='expired' WHERE conv_id=? AND kind='reply' AND status='pending'", cid)
        self.notify(cid)
        if self.conv(cid)["status"] in ("active", "paused", "manual"):
            self.spawn(self.process(cid, mid, text or "", att))
        return mid

    async def process(self, cid, mid, text, att=None, again=False):
        async with self.locks.setdefault(cid, asyncio.Lock()):
            att = att or json.loads(self.db.one("SELECT attachment a FROM messages WHERE id=?", mid)["a"] or "null")
            if att and att.get("file") and not self.db.one("SELECT 1 FROM derived WHERE msg_id=?", mid):
                await media.derive(self.db, mid, att)
            tid = f"{cid}:{mid}" + (f":{secrets.token_hex(3)}" if again else "")
            try:
                await self.graph.ainvoke({"conv_id": cid, "msg_id": mid, "text": text}, {"configurable": {"thread_id": tid}})
                self.db.run("UPDATE approvals SET thread_id=? WHERE conv_id=? AND thread_id='' AND status='pending'", tid, cid)
            except Exception as e:
                self.db.audit("system", "agent error", f"message {mid}", {"error": f"{type(e).__name__}: {e}"[:400]})
                self.alert(cid, mid, "stop", f"The agents stopped on this message ({type(e).__name__}). Take over or resume to retry.")
            self.notify(cid)

    def context(self, s):
        cid, c = s["conv_id"], self.conv(s["conv_id"])
        inds = self.db.all("SELECT * FROM indicators WHERE conv_id=? AND status!='rejected' ORDER BY id", cid)
        have = {i["type"] for i in inds}
        asked = {r["goal"]: r["n"] for r in self.db.all("SELECT goal, COUNT(*) n FROM asks WHERE conv_id=? GROUP BY goal", cid)}
        return dict(history=self.db.all("SELECT * FROM (SELECT * FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT 14) ORDER BY id", cid),
                    known={i["type"]: i["corrected"] or i["value"] for i in inds}, new=s.get("new", []), conflict=s.get("conflict") or None,
                    just_dodged=s.get("just_dodged", ""), dodged=[r["goal"] for r in self.db.all("SELECT DISTINCT goal FROM asks WHERE conv_id=? AND outcome='dodged'", cid)],
                    missing=[g for g in c["goals"] if not GOAL_TYPES[g] & have], asked=asked, goals=c["goals"], objective=c["objective"],
                    language=c["language"], asks_secret=bool(self.db.one("SELECT 1 FROM patterns WHERE msg_id=? AND rule='asks_secret'", s["msg_id"])))

    # --- outgoing --------------------------------------------------------------
    def _sent(self, cid, text, author, pid, goal=None):
        mid = self.db.add_message(conv_id=cid, direction="out", author=author, text=text)
        self.db.insert("delivery", msg_id=mid, status="sent", platform_msg_id=pid, ts=now())
        if goal and goal != "none":
            self.db.insert("asks", conv_id=cid, msg_id=mid, goal=goal)
        self.db.audit("AI agent" if author == "ai" else author, "message sent", f"message {mid}")
        self.notify(cid)
        return mid

    async def send(self, cid, text, author, goal=None, reply_to=None):
        c = self.conv(cid)
        if author == "ai":
            if c["mode"] != "simulated" or config.REPLY_DELAY:
                await asyncio.sleep(config.REPLY_DELAY)
            c = self.conv(cid)
            newer = self.db.one("SELECT 1 FROM messages WHERE conv_id=? AND direction='in' AND id>?", cid, reply_to or 1 << 60)
            if c["status"] != "active" or newer:   # paused, taken over or overtaken while the reply was being written
                return None
        elif c["status"] not in ("active", "paused", "manual"):
            raise Bad(f"The conversation is {c['status']}, so nothing can be sent.")
        try:
            if c["mode"] == "simulated":
                pid = None
            else:
                pid = await self.connectors[c["platform"]].send(c, text)
                self.bump(c["platform"], "sent")
            return self._sent(cid, text, author, pid, goal)
        except SendError as e:
            mid = self.db.add_message(conv_id=cid, direction="out", author=author, text=text)
            self.db.insert("delivery", msg_id=mid, status="failed", detail=str(e), ts=now())
            self.db.audit("system", "delivery failed", f"message {mid}", {"reason": str(e)})
            self.alert(cid, mid, "stop", f"Message not delivered. {e}")
            return None

    def hold_reply(self, cid, msg_id, reason, draft):
        self.db.insert("approvals", conv_id=cid, kind="reply", reason=reason, payload={"draft": draft, "reply_to": msg_id}, thread_id="", ts=now())
        if "asked for an investigator" in reason or "limit" in reason:
            self.set_status(cid, "paused", "Waiting for an investigator: " + reason + ".", "Safety gate")
        self.db.audit("Safety gate", "reply held", f"conversation {cid}", {"reason": reason, "draft": draft})

    async def decide(self, actor, aid, text):
        """text=None rejects the draft; otherwise the investigator's wording is sent."""
        a = self.db.one("SELECT * FROM approvals WHERE id=?", aid)
        if not a or a["status"] != "pending":
            raise Bad("This request has already been handled.")
        if text is not None and not text.strip():
            raise Bad("Write the message you want to send.")
        if not a["thread_id"]:
            raise Bad("The agents are still finishing. Try again in a moment.")
        self.db.run("UPDATE approvals SET status=?, decided_by=?, decided_at=? WHERE id=?", "accepted" if text else "rejected", actor, now(), aid)
        self.db.audit(actor, "held reply " + ("sent" if text else "discarded"), f"approval {aid}")
        async with self.locks.setdefault(a["conv_id"], asyncio.Lock()):
            await self.graph.ainvoke(Command(resume={"text": text.strip() if text else ""}), {"configurable": {"thread_id": a["thread_id"]}})
        self.notify(a["conv_id"])

    # --- honeytokens -------------------------------------------------------------
    def issue_token(self, actor, cid, kind):
        c = self.conv(cid)
        if not c["allow_honeytokens"]:
            raise Bad("Honeytokens are not part of the approved scope for this conversation.")
        if c["status"] not in ("active", "paused", "manual"):
            raise Bad(f"The conversation is {c['status']}.")
        slug = secrets.token_urlsafe(9)
        base = config.PUBLIC_URL or f"http://127.0.0.1:{config.PORT}"
        value = f"{base}/t/{slug}" if kind == "link" else f"meera.{secrets.token_hex(3)}@example.invalid"
        self.db.run("UPDATE honeytokens SET state='rotated', retired_at=? WHERE conv_id=? AND kind=? AND state='active'", now(), cid, kind)
        self.db.insert("honeytokens", conv_id=cid, kind=kind, value=value, slug=slug, ts=now())
        self.db.audit(actor, "honeytoken issued", f"conversation {cid}", {"kind": kind, "value": value})
        self.notify(cid)
        return value

    def token_opened(self, slug, agent):
        t = self.db.one("SELECT * FROM honeytokens WHERE slug=? AND kind='link'", slug)
        if t:
            self.db.insert("honeyhits", token_id=t["id"], conv_id=t["conv_id"], detail=agent[:200], ts=now())
            self.alert(t["conv_id"], None, "info", f"A honeytoken link given only in this conversation was opened ({t['state']}).")
            self.db.audit("system", "honeytoken opened", f"conversation {t['conv_id']}", {"token": t["id"]})

    # --- review --------------------------------------------------------------------
    def review(self, actor, table, rid, status, corrected=None, remarks=None):
        if table not in ("indicators", "relations", "contradictions") or status not in ("pending", "accepted", "rejected"):
            raise Bad("Unknown review action.")
        r = self.db.one(f"SELECT * FROM {table} WHERE id=?", rid)
        if not r:
            raise Bad("That item does not exist.")
        self.db.run(f"UPDATE {table} SET status=? WHERE id=?", status, rid)
        if corrected is not None and table == "indicators":
            self.db.run("UPDATE indicators SET corrected=? WHERE id=?", corrected.strip() or None, rid)
        if remarks is not None and table != "contradictions":
            self.db.run(f"UPDATE {table} SET remarks=? WHERE id=?", remarks, rid)
        self.db.audit(actor, f"{table[:-1]} {status}", f"{table[:-1]} {rid}", {"corrected": corrected, "remarks": remarks})
        self.notify(r.get("conv_id") or r.get("conv_a"))
