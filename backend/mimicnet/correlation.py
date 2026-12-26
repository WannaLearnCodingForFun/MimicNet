"""Cross-platform correlation. Exact identifier matches and wording similarity are kept as different kinds of link.
Neither ever states that two accounts are the same person."""
from rapidfuzz import fuzz

from .db import now
from .extraction import HARD

SIMILAR_AT = 88


def correlate(db, conv_id, msg_id):
    found = []

    def add(**k):
        a, b = k["conv_a"], k["conv_b"]
        if b and a > b:
            k.update(conv_a=b, conv_b=a, msg_a=k["msg_b"], msg_b=k["msg_a"])
        k["intel_id"], k["conv_b"] = k.get("intel_id") or 0, k["conv_b"] or 0
        if db.insert("relations", ignore=True, ts=now(), **k):
            found.append(k)

    for i in db.all("SELECT * FROM indicators WHERE msg_id=? AND status!='rejected'", msg_id):
        if i["type"] not in HARD:
            continue
        fam = {"url": "('url','domain')", "domain": "('url','domain')", "handle": "('handle','telegram','social')",
               "telegram": "('handle','telegram','social')", "social": "('handle','telegram','social')",
               "phone": "('phone','whatsapp')", "whatsapp": "('phone','whatsapp')"}.get(i["type"], f"('{i['type']}')")
        for o in db.all(f"SELECT conv_id, MIN(msg_id) msg_id FROM indicators WHERE normalized=? AND type IN {fam} AND conv_id!=? "
                        "AND status!='rejected' GROUP BY conv_id", i["normalized"], conv_id):
            add(conv_a=conv_id, conv_b=o["conv_id"], msg_a=msg_id, msg_b=o["msg_id"], kind="exact", basis_type=i["type"], basis=i["normalized"], score=100)
        for n in db.all(f"SELECT * FROM intel WHERE normalized=? AND type IN {fam}", i["normalized"]):
            add(conv_a=conv_id, conv_b=None, intel_id=n["id"], msg_a=msg_id, msg_b=None, kind="exact", basis_type=i["type"], basis=i["normalized"], score=100)
    m = db.one("SELECT * FROM messages WHERE id=?", msg_id)
    if len(m["text"]) >= 40:
        best = {}
        for o in db.all("SELECT id,conv_id,text FROM messages WHERE direction='in' AND conv_id!=? AND length(text)>=40", conv_id):
            s = round(fuzz.token_sort_ratio(m["text"].lower(), o["text"].lower()))
            if s >= SIMILAR_AT and s > best.get(o["conv_id"], (0,))[0]:
                best[o["conv_id"]] = (s, o["id"])
        for c, (s, mid) in best.items():
            if not db.one("SELECT 1 FROM relations WHERE kind='similar' AND conv_a=? AND conv_b=?", *sorted((conv_id, c))):
                add(conv_a=conv_id, conv_b=c, msg_a=msg_id, msg_b=mid, kind="similar", basis_type="wording", basis="near-identical message", score=s)
    return found
