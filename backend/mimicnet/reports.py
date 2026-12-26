"""Case dossier and exports. Everything is assembled from stored records; no model writes any part of a report."""
import csv
import io
import json
import re
from xml.sax.saxutils import escape

from . import config, patterns
from .db import now, sha

LABEL = {"telegram": "Telegram", "messenger": "Messenger", "instagram": "Instagram", "whatsapp": "WhatsApp", "x": "X", "ecommerce": "E-commerce"}
CLASS = {"observed": "Observed identifier", "claim": "Unverified claim", "inference": "AI inference"}
TYPE = {"upi": "UPI ID", "ifsc": "IFSC", "url": "Website address", "domain": "Domain", "bank_account": "Bank account", "person": "Associated person",
        "wallet": "Crypto wallet", "handle": "Account handle", "social": "Social profile", "telegram": "Telegram ID", "whatsapp": "WhatsApp ID",
        "fee": "Amount asked (Rs)", "company": "Organisation", "offer": "Scheme or product"}
MODE = {"live": "live platform", "simulated": "simulated, not a live integration", "browser": "browser session on an authorised test site"}
tname = lambda t: TYPE.get(t, t.capitalize())


def dossier(svc, case_id):
    db = svc.db
    case = db.one("SELECT * FROM cases WHERE id=?", case_id)
    if not case:
        return None
    convs = []
    for c in db.all("SELECT * FROM conversations WHERE case_id=? ORDER BY id", case_id):
        cid = c["id"]
        c["goals"] = json.loads(c["goals"] or "[]")
        c["messages"] = db.all("SELECT m.*, d.status delivery, d.detail delivery_detail, d.platform_msg_id sent_id FROM messages m "
                               "LEFT JOIN delivery d ON d.msg_id=m.id WHERE conv_id=? ORDER BY m.id", cid)
        for m in c["messages"]:
            m["attachment"] = json.loads(m["attachment"]) if m["attachment"] else None
            m["derived"] = db.all("SELECT kind,text,engine FROM derived WHERE msg_id=?", m["id"]) if m["attachment"] else []
        c["indicators"] = db.all("SELECT * FROM indicators WHERE conv_id=? ORDER BY id", cid)
        c["contradictions"] = db.all("SELECT * FROM contradictions WHERE conv_id=? ORDER BY id", cid)
        c["patterns"] = db.all("SELECT * FROM patterns WHERE conv_id=? ORDER BY id", cid)
        c["fraud"] = patterns.suggest(c["patterns"])
        c["dodged"] = [r["goal"] for r in db.all("SELECT DISTINCT goal FROM asks WHERE conv_id=? AND outcome='dodged'", cid)]
        c["captures"] = db.all("SELECT * FROM captures WHERE conv_id=? ORDER BY id", cid)
        c["honeytokens"] = db.all("SELECT h.*, (SELECT COUNT(*) FROM honeyhits x WHERE x.token_id=h.id) hits FROM honeytokens h WHERE conv_id=? ORDER BY id", cid)
        c["runs"] = db.all("SELECT * FROM agent_runs WHERE conv_id=? ORDER BY id", cid)
        for r in c["runs"]:
            r["detail"] = json.loads(r["detail"])
        c["turns"] = svc.turns(cid)
        convs.append(c)
    ids = {c["id"] for c in convs}
    rel = []
    for r in db.all("SELECT * FROM relations ORDER BY id"):
        if r["conv_a"] in ids or r["conv_b"] in ids:
            r["intel"] = db.one("SELECT * FROM intel WHERE id=?", r["intel_id"]) if r["intel_id"] else None
            for k in "ab":
                r["peer_" + k] = db.one("SELECT c.id, c.peer_name, c.platform, c.mode, k.ref case_ref FROM conversations c LEFT JOIN cases k ON k.id=c.case_id WHERE c.id=?", r["conv_" + k]) if r["conv_" + k] else None
                m = db.one("SELECT text FROM messages WHERE id=?", r["msg_" + k]) if r["msg_" + k] else None
                r["text_" + k] = m["text"] if m else None
            rel.append(r)
    return dict(case=case, conversations=convs, relations=rel, remarks=db.all("SELECT * FROM remarks WHERE case_id=? ORDER BY id", case_id),
                exports=db.all("SELECT * FROM exports WHERE case_id=? ORDER BY id DESC", case_id), follow_up=follow_up(convs, rel))


def follow_up(convs, rel):
    out = []
    pend = [r for r in rel if r["status"] == "pending"]
    if pend:
        out.append(f"Review {len(pend)} proposed account link{'s' if len(pend) > 1 else ''} against the source messages.")
    types = {}
    for c in convs:
        for i in c["indicators"]:
            if i["status"] != "rejected":
                types.setdefault(i["type"], set()).add(i["corrected"] or i["value"])
    lst = lambda k: ", ".join(sorted(types[k])[:4])
    for k, t in (("upi", "Request account-holder details for {} from the payment provider through the proper legal process."),
                 ("bank_account", "Request account-holder details for account {} from the bank through the proper legal process."),
                 ("phone", "Request subscriber details for {} through the proper legal process."),
                 ("url", "Preserve and check the registration details of {}."), ("wallet", "Trace public transactions of {}.")):
        if k in types:
            out.append(t.format(lst(k)))
    for c in convs:
        for x in c["contradictions"]:
            if x["status"] != "rejected":
                out.append(f"Resolve conflicting {tname(x['field']).lower().replace(' (rs)', '')} from {c['peer_name']}: \"{x['value_a']}\" and \"{x['value_b']}\".")
        if c["dodged"]:
            out.append(f"{c['peer_name']} avoided questions about: {', '.join(c['dodged'])}.")
    return out or ["No follow-up yet. Continue the approved conversations."]


def summary(c):
    """Plain sentences built from the records, each pointing at its message."""
    m = c["messages"]
    if not m:
        return "No messages yet."
    out = [f"{len(m)} messages between {m[0]['ts'][:16].replace('T', ' ')} and {m[-1]['ts'][:16].replace('T', ' ')} UTC."]
    seen = {}
    for i in c["indicators"]:
        if i["status"] != "rejected":
            seen.setdefault((i["type"], i["normalized"]), i)
    part = lambda ts: ", ".join(f"{i['corrected'] or i['value']} (MSG-{i['msg_id']})" for (t, _), i in seen.items() if t in ts)
    for label, ts in (("It gave the name", ("name",)), ("It claimed to represent", ("company",)), ("It said it was based in", ("location",)),
                      ("It named other people:", ("person",)), ("It asked for payment to", ("upi", "bank_account", "wallet")), ("The amounts asked were Rs", ("fee",))):
        if part(ts):
            out.append(f"{label} {part(ts)}.")
    if c["contradictions"]:
        out.append(f"{len(c['contradictions'])} statement{'s' if len(c['contradictions']) > 1 else ''} changed during the conversation.")
    return " ".join(out)


def _rows(d):
    ref = d["case"]["ref"]
    hdr = ["Case reference", "Platform", "Mode", "Account", "Conversation status", "Record", "Type", "Value", "Corrected value", "Classification", "Source",
           "Verification", "Evidence reference", "Original message", "Recorded at (UTC)", "Remarks"]
    rows = []
    for c in d["conversations"]:
        txt = {m["id"]: m["text"] for m in c["messages"]}
        base = [ref, LABEL[c["platform"]], c["mode"], c["peer_name"], c["status"]]
        for i in c["indicators"]:
            rows.append(base + ["Identifier", tname(i["type"]), i["value"], i["corrected"], CLASS[i["klass"]], i["source"], i["status"], f"MSG-{i['msg_id']}", txt.get(i["msg_id"]), i["ts"], i["remarks"]])
        for x in c["contradictions"]:
            rows.append(base + ["Contradiction", tname(x["field"]), f"{x['value_a']} / {x['value_b']}", "", CLASS["inference"], "rule", x["status"], f"MSG-{x['msg_a']}, MSG-{x['msg_b']}", txt.get(x["msg_b"]), x["ts"], ""])
        for f in c["fraud"]:
            rows.append(base + ["Fraud classification", "Suggested", f["category"], "", CLASS["inference"], "rule", "pending", ", ".join(f"MSG-{s['msg_id']}" for s in f["support"]), "; ".join(s["phrase"] for s in f["support"]), "", ""])
    for r in d["relations"]:
        a, b = r["peer_a"], r["peer_b"]
        rows.append([ref, LABEL[a["platform"]], a["mode"], a["peer_name"], "", "Account link", "Exact identifier" if r["kind"] == "exact" else f"Similar wording ({r['score']}/100)",
                     f"{r['basis']} also in {b['peer_name'] + ' (' + LABEL[b['platform']] + ')' if b else r['intel']['ref']}", "", CLASS["inference"], "rule", r["status"],
                     f"MSG-{r['msg_a']}" + (f", MSG-{r['msg_b']}" if r["msg_b"] else ""), r["text_a"], r["ts"], r["remarks"]])
    return hdr, [["" if v is None else v for v in r] for r in rows]


def _safe(v):   # a cell that starts like a formula would run when opened in a spreadsheet
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v


def to_csv(d):
    b = io.StringIO()
    w = csv.writer(b)
    h, rows = _rows(d)
    w.writerow(h)
    w.writerows([[_safe(v) for v in r] for r in rows])
    return b.getvalue().encode("utf-8-sig")


def to_xlsx(d):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()

    def sheet(title, hdr, rows, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append(hdr)
        for r in rows:
            ws.append([re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v) if isinstance(v, str) else v for v in r])
            for c in ws[ws.max_row]:
                if isinstance(c.value, str):
                    c.data_type = "s"
                c.alignment = Alignment(wrap_text=True, vertical="top")
        for i, c in enumerate(ws[1], 1):
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="143B36")
            longest = max([len(str(hdr[i - 1]))] + [len(str(r[i - 1] or "")) for r in rows])
            ws.column_dimensions[get_column_letter(i)].width = min(max(12, longest + 2), 48)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    h, rows = _rows(d)
    sheet("Intelligence", h, rows, True)
    sheet("Messages", ["Evidence reference", "Platform", "Mode", "Account", "Direction", "Author", "Original text", "Platform message ID", "Recorded at (UTC)", "Delivery", "Attachment", "SHA-256"],
          [[f"MSG-{m['id']}", LABEL[c["platform"]], c["mode"], c["peer_name"], "incoming" if m["direction"] == "in" else "outgoing", m["author"], m["text"], m["platform_msg_id"] or m["sent_id"], m["ts"],
            (m["delivery"] or "received") + (f": {m['delivery_detail']}" if m["delivery_detail"] else ""), m["attachment"]["name"] if m["attachment"] else "", m["sha256"]] for c in d["conversations"] for m in c["messages"]])
    sheet("AI actions", ["Account", "For message", "Agent", "Finding or decision", "Reasoning", "Engine", "At (UTC)"],
          [[c["peer_name"], f"MSG-{r['msg_id']}", r["agent"], r["summary"], r["detail"].get("understood", ""), r["engine"], r["ts"]] for c in d["conversations"] for r in c["runs"]])
    sheet("Web pages", ["Account", "Address", "Page title", "Action", "Element", "Why it was chosen", "SHA-256", "At (UTC)"],
          [[c["peer_name"], x["url"], x["title"], x["action"], x["element"], x["reasoning"], x["sha256"], x["ts"]] for c in d["conversations"] for x in c["captures"]])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def to_json(d):
    return json.dumps({"case": d["case"], "note": "Original records. AI summaries are not included in this file.",
                       "conversations": [{k: c[k] for k in ("id", "platform", "mode", "account", "peer_id", "peer_name", "url", "status", "objective", "approved_by", "approved_at", "messages", "captures")} for c in d["conversations"]]},
                      ensure_ascii=False, indent=2).encode()


def _fonts():
    """Hindi needs a font with Devanagari; the bundled one is used when present."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    f = config.ROOT / "backend" / "fonts"
    if "Body" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Body", str(f / "AnekDevanagari-Regular.ttf"), shapable=True))
        pdfmetrics.registerFont(TTFont("Bold", str(f / "AnekDevanagari-Bold.ttf"), shapable=True))
        pdfmetrics.registerFontFamily("Body", normal="Body", bold="Bold", italic="Body", boldItalic="Bold")


def to_pdf(d, exported_at):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    _fonts()
    ink, line, violet = colors.HexColor("#143B36"), colors.HexColor("#B9C9C4"), colors.HexColor("#5B2A9E")
    st = lambda n, **k: ParagraphStyle(n, **{**dict(fontName="Body", fontSize=9.5, leading=13, textColor=ink, shaping=1), **k})
    B, S, H1, H2, H3 = st("b"), st("s", fontSize=8, leading=10.5), st("h1", fontName="Bold", fontSize=20, leading=25), st("h2", fontName="Bold", fontSize=13.5, leading=18, spaceBefore=12, spaceAfter=5, keepWithNext=1), st("h3", fontName="Bold", fontSize=10.5, leading=14, spaceBefore=8, spaceAfter=3, keepWithNext=1)
    e = lambda v: escape(str("" if v is None else v)).replace("\n", "<br/>").replace("₹", "Rs ")
    P = lambda v, s=B: Paragraph(e(v), s)
    W = 174 * mm

    def table(hdr, rows, widths):
        t = Table([[Paragraph(f"<b>{e(h)}</b>", S) for h in hdr]] + [[P(v, S) for v in r] for r in rows], colWidths=[w * W for w in widths], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDE8E4")), ("LINEBELOW", (0, 0), (-1, -1), .4, line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t
    k, convs = d["case"], d["conversations"]
    fl = [P(f"Investigation report {k['ref']}", H1), P(k["title"]), Spacer(1, 4),
          Paragraph("<b>These are investigative leads, not proof of identity.</b> A shared identifier does not show that two accounts belong to the same person." +
                    (" This case uses synthetic data." if k["synthetic"] else ""), st("w", textColor=violet)), P("Case information", H2),
          table(["Field", "Detail"], [["Suspected category", k["category"]], ["Background", k["background"]], ["Leads supplied", k["leads"]], ["Earlier references", k["previous_refs"]], ["Opened", f"{k['created_at']} by {k['created_by']}"], ["Report exported", exported_at]], [.25, .75]),
          P("Platforms and accounts", H2),
          table(["Account", "Platform", "Status", "Approved by", "Fraud type suggested"], [[c["peer_name"], f"{LABEL[c['platform']]} ({MODE[c['mode']]})", c["status"], c["approved_by"] or "not approved", c["fraud"][0]["category"] if c["fraud"] else "none yet"] for c in convs], [.22, .28, .13, .14, .23]),
          P("Account links", H2)]
    if d["relations"]:
        fl.append(table(["Link", "Accounts", "Evidence", "Verification"], [[("Exact: " if r["kind"] == "exact" else f"Similar wording {r['score']}/100: ") + r["basis"], f"{r['peer_a']['peer_name']} and {r['peer_b']['peer_name'] if r['peer_b'] else r['intel']['ref'] + ' (' + r['intel']['note'] + ')'}",
                                                                            f"MSG-{r['msg_a']}" + (f", MSG-{r['msg_b']}" if r["msg_b"] else ""), r["status"] + (f". {r['remarks']}" if r["remarks"] else "")] for r in d["relations"]], [.34, .32, .16, .18]))
    else:
        fl.append(P("No shared identifiers found."))
    fl += [P("Recommended follow-up", H2)] + [Paragraph("• " + e(x), B) for x in d["follow_up"]]
    for c in convs:
        fl += [P(f"Account profile: {c['peer_name']}", H2), P(f"{LABEL[c['platform']]}, {MODE[c['mode']]}. {c['turns']} AI replies of {c['max_turns']} allowed. Furthest stage: {c['stage']}." + (f" Address: {c['url']}" if c["url"] else "")), P(f"Approved objective: {c['objective'] or 'none'}")]
        fl += [P("Conversation summary", H3), P(summary(c))]
        if c["fraud"]:
            fl += [P("Suggested fraud type", H3)] + [P(f"{f['category']}: " + ", ".join(f"\"{s['phrase']}\" (MSG-{s['msg_id']})" for s in f["support"])) for f in c["fraud"]]
        if c["indicators"]:
            fl += [P("Extracted details", H3), table(["Type", "Value", "Classification", "Evidence", "Verification"], [[tname(i["type"]), i["value"] + (f" (corrected: {i['corrected']})" if i["corrected"] else ""), CLASS[i["klass"]], f"MSG-{i['msg_id']}", i["status"]] for i in c["indicators"]], [.19, .37, .19, .12, .13])]
        if c["contradictions"]:
            fl += [P("Contradictions", H3)] + [P(f"{tname(x['field'])}: \"{x['value_a']}\" (MSG-{x['msg_a']}), later \"{x['value_b']}\" (MSG-{x['msg_b']}). {x['status']}.") for x in c["contradictions"]]
        open_q = [g for g in c["goals"]if g in c["dodged"]]
        if open_q:
            fl += [P("Unresolved questions", H3), P("Asked but not answered: " + ", ".join(open_q))]
        if c["messages"]:
            fl += [P("Conversation timeline (original messages)", H3), table(["Reference", "Time (UTC)", "From", "Message"], [[f"MSG-{m['id']}", m["ts"][:19].replace("T", " "), {"account": c["peer_name"], "ai": "AI decoy"}.get(m["author"], "Investigator"),
                     m["text"] + (f"\n[attachment {m['attachment']['name']}, SHA-256 {m['attachment'].get('sha256', 'not downloaded')}]" if m["attachment"] else "") + ("\n[not delivered: " + (m["delivery_detail"] or "") + "]" if m["delivery"] == "failed" else "")] for m in c["messages"]], [.12, .19, .19, .5])]
    if d["remarks"]:
        fl += [P("Investigator remarks", H2)] + [P(f"{r['ts'][:16].replace('T', ' ')} {r['actor']}: {r['text']}") for r in d["remarks"]]
    fl += [KeepTogether([P("How to read this report", H2), P("Observed identifier: appears word for word in a message. Unverified claim: something the account says about itself. AI inference: a suggestion produced by rules or a model. MSG numbers refer to the original message records, whose SHA-256 hashes are in the XLSX export.")])]

    def foot(cv, doc):
        cv.setFont("Body", 8)
        cv.setFillColor(ink)
        cv.drawString(18 * mm, 10 * mm, f"{k['ref']}  Exported {exported_at}")
        cv.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")
    b = io.BytesIO()
    SimpleDocTemplate(b, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title=f"Investigation report {k['ref']}", author="MimicNet").build(fl, onFirstPage=foot, onLaterPages=foot)
    return b.getvalue()


def export(svc, actor, case_id, kind):
    d, ts = dossier(svc, case_id), now()
    data = {"pdf": lambda: to_pdf(d, ts), "csv": lambda: to_csv(d), "xlsx": lambda: to_xlsx(d), "json": lambda: to_json(d)}[kind]()
    ref = re.sub(r"[^\w-]", "_", d["case"]["ref"])
    name = f"{ref}-{'conversations' if kind == 'json' else 'report' if kind == 'pdf' else 'intelligence'}-{re.sub(r'[^0-9]', '', ts)[:17]}.{kind}"
    (config.EXPORTS / name).write_bytes(data)
    h = sha(data)
    (config.EXPORTS / (name + ".sha256")).write_text(f"{h}  {name}\n")
    svc.db.insert("exports", case_id=case_id, kind=kind, file=name, sha256=h, actor=actor, ts=ts)
    svc.db.audit(actor, f"{kind} exported", d["case"]["ref"], {"file": name, "sha256": h})
    svc.notify()
    return {"file": name, "sha256": h}
