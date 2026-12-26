"""Fraud phrase library (English, Hinglish, Hindi). Every suggestion keeps the exact phrase that triggered it."""
import re

R = lambda s: re.compile(s, re.I)
RULES = [  # id, category, stage, regex
    ("easy_income", "Task-based scam", "hook", R(r"like (?:youtube )?videos?|rate hotels|simple tasks?|complete tasks?|daily task")),
    ("wfh_job", "Fake employment and recruitment", "hook", R(r"work from home|part[- ]time (?:work|job)|you are selected|job offer|ghar baithe|घर बैठे")),
    ("job_fee", "Fake employment and recruitment", "payment", R(r"registration (?:fee|charge)|training fee|joining fee|security deposit")),
    ("guaranteed", "Online investment and trading fraud", "hook", R(r"guaranteed (?:profit|return)|double your money|100% profit|paisa double|sure[- ]shot|\d+% (?:daily|weekly|monthly) (?:profit|return)")),
    ("trading_group", "Online investment and trading fraud", "trust", R(r"vip (?:group|signal)|trading (?:group|tips|app)|ipo allotment|crypto (?:mining|trading)")),
    ("deep_discount", "Fraudulent e-commerce", "hook", R(r"[5-9]\d% off|clearance (?:sale|stock)|customs (?:seized|auction)|lowest price|warehouse sale")),
    ("advance_only", "Fraudulent e-commerce", "payment", R(r"(?:advance|booking) (?:amount|payment)|no cash on delivery|cod not available|prepaid only")),
    ("kyc_block", "Customer-care impersonation", "pressure", R(r"kyc (?:expired|pending|update)|account (?:will be|is) (?:blocked|suspended)|sim (?:will be )?block|electricity.{0,20}disconnect")),
    ("remote_app", "Customer-care impersonation", "payment", R(r"any ?desk|team ?viewer|quick ?support|screen shar")),
    ("instant_loan", "Loan and financial-service fraud", "hook", R(r"instant loan|loan approved|no cibil|pre-approved loan|loan of (?:rs|₹)")),
    ("loan_fee", "Loan and financial-service fraud", "payment", R(r"processing fee|insurance fee|file charge|gst charge")),
    ("refundable", None, "payment", R(r"refundable|will be refunded|wapas mil|money back")),
    ("urgency", None, "pressure", R(r"only \d+ (?:slots?|seats?|pieces?|left)|last chance|urgent|immediately|offer ends|right now|abhi karo|jaldi|तुरंत|limited (?:time|offer|stock)")),
    ("trust_me", None, "trust", R(r"trust me|100% (?:genuine|safe|legal)|government (?:approved|registered)|bharosa|genuine company")),
    ("secrecy", None, "pressure", R(r"don'?t tell|keep (?:it|this) secret|kisi ko mat|do not share this with")),
    ("asks_secret", None, "payment", R(r"(?:send|share|tell|give|batao|bhejo).{0,25}\b(?:otp|cvv|pin|password)\b|\b(?:otp|cvv)\b.{0,15}(?:batao|bhejo|send|share)")),
    ("pay_now", None, "payment", R(r"\b(?:pay|transfer|send|deposit)\b.{0,40}(?:₹|rs|upi|amount|fee|now)|paise? bhej|payment karo|scan.{0,15}qr")),
]
STAGES = ["none", "hook", "trust", "pressure", "payment"]


def scan(text):
    return [dict(rule=i, category=c, stage=s, phrase=m.group(0).strip()) for i, c, s, rx in RULES if (m := rx.search(text))]


def further(a, b):
    return a if STAGES.index(a) >= STAGES.index(b) else b


def suggest(rows):
    """Ranks categories by the number of distinct supporting rules. Counts, not probabilities."""
    by = {}
    for r in rows:
        if r["category"]:
            by.setdefault(r["category"], {}).setdefault(r["rule"], r)
    return [dict(category=c, support=[dict(rule=x["rule"], phrase=x["phrase"], msg_id=x["msg_id"]) for x in v.values()])
            for c, v in sorted(by.items(), key=lambda kv: -len(kv[1]))]
