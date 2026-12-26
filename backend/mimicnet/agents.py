"""LangGraph pipeline, run once per incoming message.

  supervisor -> extraction -> claim check -> correlation -> behaviour -+-> (paused / manual) end
                                                                      +-> conversation -> safety gate -+-> send
                                                                             ^      | one retry        +-> hold -> review (interrupt) -> send
                                                                             +------+
"""
import json
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import correlation, extraction, patterns, policy
from .db import now
from .llm import rehearse
from .persona import GOAL_TYPES

SINGLE = {"name": "name", "location": "location", "company": "company", "fee": "fee"}


class S(TypedDict, total=False):
    conv_id: int
    msg_id: int
    text: str
    new: list
    conflict: dict
    just_dodged: str
    flags: list
    plan: dict
    engine: str
    blocked: list
    tries: int
    decision: dict
    sent: int


def build(svc, checkpointer):
    db, llm = svc.db, svc.llm

    def log(s, agent, t0, summary, detail=None, engine="rules"):
        db.insert("agent_runs", conv_id=s["conv_id"], msg_id=s["msg_id"], agent=agent, summary=summary, detail=detail or {},
                  engine=engine, ms=round((time.perf_counter() - t0) * 1000), ts=now())
        svc.notify(s["conv_id"])

    async def supervisor(s):
        t0, conv = time.perf_counter(), svc.conv(s["conv_id"])
        flags = policy.incoming_flags(s["text"])
        for f in flags:
            svc.alert(s["conv_id"], s["msg_id"], "stop" if f["kind"] == "stop" else "warn", f["text"])
        lang = extraction.language(s["text"])
        db.run("UPDATE conversations SET language=? WHERE id=?", lang, s["conv_id"])
        route = "analyse and reply" if conv["status"] == "active" else "analyse only"
        log(s, "Supervisor", t0, f"Conversation is {conv['status']}: {route}.", {"flags": [f["text"] for f in flags], "language": lang})
        return {"flags": flags, "tries": 0, "blocked": []}

    async def extract(s):
        t0, engine = time.perf_counter(), "rules"
        texts = [(s["text"], None)] + [(d["text"], d["kind"]) for d in db.all("SELECT * FROM derived WHERE msg_id=? AND text!=''", s["msg_id"])]
        items = []
        for text, src in texts:
            found = extraction.extract(text)
            if await llm.available():
                try:
                    have = {(i["type"], i["normalized"]) for i in found}
                    kinds = {i["type"] for i in found}
                    found += [i for i in extraction.ground(text, await llm.facts(text))
                              if (i["type"], i["normalized"]) not in have and not (i["type"] in SINGLE and i["type"] in kinds)]
                    engine = f"rules + {llm.model}"
                except Exception as e:
                    svc.alert(s["conv_id"], s["msg_id"], "warn", f"The local model failed during extraction ({type(e).__name__}). Pattern rules still ran.")
            for i in found:
                if src:
                    i.update(start=None, end=None, source=src)
            items += found
        new = []
        for i in items:
            seen = db.one("SELECT 1 FROM indicators WHERE conv_id=? AND type=? AND normalized=?", s["conv_id"], i["type"], i["normalized"])
            if db.insert("indicators", ignore=True, conv_id=s["conv_id"], msg_id=s["msg_id"], ts=now(), **i) and not seen:
                new.append({"type": i["type"], "value": i["value"], "normalized": i["normalized"]})
        log(s, "Extraction", t0, ", ".join(f"{i['type'].replace('_', ' ')}: {i['value']}" for i in new) or "No new details in this message.", {"new": new}, engine)
        return {"new": new}

    async def claims(s):
        """Claim ledger: a single-valued fact that changes is a contradiction. Also settles whether the last question was answered."""
        t0, notes = time.perf_counter(), []
        for i in s["new"]:
            if i["type"] in SINGLE:
                old = db.one("SELECT * FROM indicators WHERE conv_id=? AND type=? AND msg_id<? AND normalized!=? AND status!='rejected' ORDER BY id DESC LIMIT 1",
                             s["conv_id"], i["type"], s["msg_id"], i["normalized"])
                if old and old["normalized"] not in i["normalized"] and i["normalized"] not in old["normalized"]:
                    if db.insert("contradictions", ignore=True, conv_id=s["conv_id"], field=i["type"], value_a=old["value"], msg_a=old["msg_id"],
                                 value_b=i["value"], msg_b=s["msg_id"], ts=now()):
                        notes.append(f"{i['type']} changed from {old['value']} to {i['value']}")
        dodged = ""
        ask = db.one("SELECT * FROM asks WHERE conv_id=? AND outcome='open' ORDER BY id DESC LIMIT 1", s["conv_id"])
        if ask:
            got = {r["type"] for r in db.all("SELECT type FROM indicators WHERE msg_id=?", s["msg_id"])}
            ok = bool(got & GOAL_TYPES[ask["goal"]])
            db.run("UPDATE asks SET outcome=? WHERE id=?", "answered" if ok else "dodged", ask["id"])
            if not ok:
                dodged = ask["goal"]
                notes.append(f"did not answer the question about {ask['goal']}")
        c = db.one("SELECT * FROM contradictions WHERE conv_id=? AND probed=0 AND status!='rejected' ORDER BY id LIMIT 1", s["conv_id"])
        log(s, "Claim check", t0, (lambda x: x[0].upper() + x[1:] + ".")("; ".join(notes)) if notes else "Consistent with earlier statements.")
        return {"just_dodged": dodged, "conflict": {"id": c["id"], "field": c["field"], "a": c["value_a"], "b": c["value_b"]} if c else {}}

    async def correlate(s):
        t0 = time.perf_counter()
        r = correlation.correlate(db, s["conv_id"], s["msg_id"])
        ex, sim = sum(x["kind"] == "exact" for x in r), sum(x["kind"] == "similar" for x in r)
        parts = ([f"{ex} exact identifier match{'es' if ex > 1 else ''}"] if ex else []) + ([f"{sim} similar wording"] if sim else [])
        if r:
            svc.alert(s["conv_id"], s["msg_id"], "info", "Possible link found: " + " and ".join(parts) + ". Review it under Connections.")
        log(s, "Correlation", t0, (" and ".join(parts) + ", waiting for review.") if r else "No match with other conversations or records.", {"links": r})
        return {}

    async def behaviour(s):
        t0, conv = time.perf_counter(), svc.conv(s["conv_id"])
        hits, stage = patterns.scan(s["text"]), conv["stage"]
        for h in hits:
            db.insert("patterns", ignore=True, conv_id=s["conv_id"], msg_id=s["msg_id"], **h)
            stage = patterns.further(stage, h["stage"])
        db.run("UPDATE conversations SET stage=? WHERE id=?", stage, s["conv_id"])
        top = patterns.suggest(db.all("SELECT * FROM patterns WHERE conv_id=?", s["conv_id"]))
        log(s, "Behaviour", t0, (", ".join(f"\"{h['phrase']}\"" for h in hits) + f". Stage: {stage}.") if hits else "No known fraud phrase.",
            {"hits": hits, "suggested": top[0]["category"] if top else None})
        return {}

    def route(s):
        if svc.conv(s["conv_id"])["status"] != "active":
            return END
        latest = db.one("SELECT MAX(id) m FROM messages WHERE conv_id=? AND direction='in'", s["conv_id"])["m"]
        return END if latest != s["msg_id"] else "conversation"   # a newer message will get the reply

    async def conversation(s):
        t0, ctx = time.perf_counter(), svc.context(s)
        if any(f["kind"] == "stop" for f in s["flags"]):
            plan, engine = dict(understood="A sensitive message arrived.", strategy="Stop and ask the investigator.", goal="none", reply="", needs_human=True), "rules"
        elif await llm.available():
            engine = llm.model
            try:
                plan = await llm.plan(ctx, "; ".join(s["blocked"]))
            except Exception as e:
                plan = dict(understood="The local model did not return a usable reply.", strategy=f"Ask the investigator ({type(e).__name__}).", goal="none", reply="", needs_human=True)
        else:
            plan, engine = rehearse(ctx), "rehearsal planner"
        log(s, "Conversation", t0, plan["strategy"], {"understood": plan["understood"], "goal": plan["goal"], "draft": plan["reply"]}, engine)
        return {"plan": plan, "engine": engine}

    async def gate(s):
        t0, conv = time.perf_counter(), svc.conv(s["conv_id"])
        turns = svc.turns(s["conv_id"])
        bad = policy.check(conv, s["plan"], turns, svc.known(s["conv_id"]), svc.tokens(s["conv_id"]))
        if s["plan"]["needs_human"]:
            bad = ["the agent asked for an investigator"]
        log(s, "Safety gate", t0, "Blocked: " + "; ".join(bad) + "." if bad else "All checks passed.", {"replies_used": f"{turns} of {conv['max_turns']}"})
        return {"blocked": bad, "tries": s["tries"] + 1}

    def after_gate(s):
        if svc.conv(s["conv_id"])["status"] != "active":
            return END
        if not s["blocked"]:
            return "send"
        retry = s["tries"] < 2 and not s["plan"]["needs_human"] and s["engine"] == llm.model and "limit" not in " ".join(s["blocked"])
        return "conversation" if retry else "hold"

    async def hold(s):
        svc.hold_reply(s["conv_id"], s["msg_id"], "; ".join(s["blocked"]), s["plan"]["reply"])
        return {}

    async def review(s):
        return {"decision": interrupt({"draft": s["plan"]["reply"], "why": s["blocked"]})}

    async def send(s):
        d = s.get("decision")
        text, author = (d["text"], "investigator") if d else (s["plan"]["reply"], "ai")
        mid = await svc.send(s["conv_id"], text, author, goal=None if d else s["plan"]["goal"], reply_to=s["msg_id"])
        if mid and not d and s.get("conflict"):
            db.run("UPDATE contradictions SET probed=1 WHERE id=?", s["conflict"]["id"])
        return {"sent": mid or 0}

    g = StateGraph(S)
    for n, f in dict(supervisor=supervisor, extraction=extract, claims=claims, correlation=correlate, behaviour=behaviour,
                     conversation=conversation, gate=gate, hold=hold, review=review, send=send).items():
        g.add_node(n, f)
    for a, b in [(START, "supervisor"), ("supervisor", "extraction"), ("extraction", "claims"), ("claims", "correlation"),
                 ("correlation", "behaviour"), ("conversation", "gate"), ("hold", "review"), ("send", END)]:
        g.add_edge(a, b)
    g.add_conditional_edges("behaviour", route, ["conversation", END])
    g.add_conditional_edges("gate", after_gate, ["send", "conversation", "hold", END])
    g.add_conditional_edges("review", lambda s: "send" if s["decision"].get("text") else END, ["send", END])
    return g.compile(checkpointer=checkpointer)
