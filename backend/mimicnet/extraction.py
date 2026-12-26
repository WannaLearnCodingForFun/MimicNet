"""Information extraction. Pattern rules find hard identifiers with exact character positions, so each item
points at the words that support it. Items are classed as:
  observed  - an identifier literally present in the message
  claim     - something the account says about itself, unverified
  inference - produced by the AI, not stated outright"""
import re
from urllib.parse import urlparse

CITIES = ("mumbai navi-mumbai delhi bengaluru bangalore hyderabad ahmedabad chennai kolkata pune jaipur surat lucknow kanpur nagpur "
          "indore thane bhopal visakhapatnam patna vadodara ghaziabad ludhiana agra nashik faridabad meerut rajkot varanasi "
          "srinagar aurangabad dhanbad amritsar allahabad prayagraj ranchi howrah coimbatore jabalpur gwalior vijayawada jodhpur "
          "madurai raipur kota guwahati chandigarh mysuru mysore noida gurgaon gurugram dehradun kochi mangalore udaipur jamtara "
          "mewat bharatpur goa shimla dubai london singapore bangkok dhaka kathmandu").split()
CITY = "|".join(c.replace("-", r"\s") for c in CITIES)
CITY_ALIAS = {"bangalore": "bengaluru", "mysore": "mysuru", "gurgaon": "gurugram", "allahabad": "prayagraj"}
NAME = r"([A-Z][a-z]{2,}(?:\s[A-Z][a-z]{2,})?)"
NOT_NAMES = set("Calling Sitting From The Our Your Company Manager Not Sorry Selected Bank Customer Support Just Very Only Here "
                "Working Genuine Agent Official Sure Happy Hello Dear Actually".split()) | {c.capitalize() for c in CITIES}

SPECS = [  # type, class, regex, group
    ("email", "observed", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b"), 0),
    ("url", "observed", re.compile(r"\bhttps?://[^\s<>\"')]+|\bwww\.[^\s<>\"')]+", re.I), 0),
    ("upi", "observed", re.compile(r"(?<![\w.@])\w[\w.\-]*@[A-Za-z][A-Za-z0-9]{1,}\b(?!\.\w)"), 0),
    ("phone", "observed", re.compile(r"(?<![\w@./])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"), 0),
    ("phone", "observed", re.compile(r"(?<!\w)\+\d{1,3}(?:[\s-]?\d){7,12}(?!\d)"), 0),
    ("telegram", "observed", re.compile(r"\b(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,})", re.I), 0),
    ("whatsapp", "observed", re.compile(r"\bwa\.me/(\d{8,15})", re.I), 0),
    ("social", "observed", re.compile(r"\b(?:instagram|facebook|twitter|x)\.com/([A-Za-z0-9_.]{3,})", re.I), 0),
    ("handle", "observed", re.compile(r"(?<![\w.])@[A-Za-z][A-Za-z0-9_.]{3,}\b"), 0),
    ("bank_account", "observed", re.compile(r"(?:a/?c|acct|account|khata)(?:\s*(?:no|number|num))?\W{0,6}(\d{9,18})\b", re.I), 1),
    ("ifsc", "observed", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), 0),
    ("wallet", "observed", re.compile(r"\b(?:0x[a-fA-F0-9]{40}|bc1[a-z0-9]{25,60}|T[1-9A-HJ-NP-Za-km-z]{33}|[13][1-9A-HJ-NP-Za-km-z]{25,34})\b"), 0),
    ("domain", "observed", re.compile(r"(?<![\w@/.-])(?:[a-z0-9-]+\.)+(?:com|in|net|org|shop|store|xyz|online|site|top|info|co|example|test)\b(?![\w@])", re.I), 0),
    ("name", "claim", re.compile(r"(?:[Mm]y name is|[Mm]era naam|[Mm]yself|मेरा नाम)\s+" + NAME), 1),
    ("name", "claim", re.compile(r"(?:\bI am|\bI'm|\b[Tt]his is|\b[Mm]ain)\s+" + NAME), 1),
    ("person", "claim", re.compile(r"\b(?:my|our)\s+(?:\w+\s)?(?:cousin|brother|sister|boss|manager|partner|senior|friend|accountant|uncle|sir)\s+" + NAME), 1),
    ("company", "claim", re.compile(r"\b((?:[A-Z][\w&]+\s){1,4}(?:Pvt\.? Ltd\.?|Private Limited|Limited|Ltd\.?|LLP|Services|Traders|Technologies|Solutions|Enterprises|Industries|Securities|Capital|Digital|Finance|Bank))\b"), 1),
    ("location", "claim", re.compile(rf"\b(?:from|in|at|based in|near|moved to|office)\s+(?:our\s+|the\s+)?({CITY})\b", re.I), 1),
    ("location", "claim", re.compile(rf"\b({CITY})\s+(?:se|mein|me|main|ka|branch|office)\b", re.I), 1),
    ("offer", "claim", re.compile(r"[^.!?\n]*(?:\bearn\b|\bprofit\b|\breturns?\b|% ?off|\bdiscount\b|\bsalary\b|\bkamao\b|\bloan of\b|\bpart[- ]time\b)[^.!?\n]*", re.I), 0),
]
FEE = re.compile(r"(?:₹|\brs\.?|\binr)\s?([\d,]{2,})", re.I)
FEE_CONTEXT = re.compile(r"\b(fee|fees|deposit|charge|charges|registration|booking|advance|token amount|processing|kyc|pay|bhejo|jama)\b", re.I)
HARD = {"email", "url", "upi", "phone", "telegram", "whatsapp", "social", "handle", "bank_account", "wallet", "domain"}


def normalize(kind, v):
    v = v.strip().rstrip(".,;:!?")
    if kind in ("phone", "whatsapp"):
        d = re.sub(r"\D", "", v)
        if len(d) == 11 and d[0] == "0":
            d = d[1:]
        return "+91" + d if len(d) == 10 else "+" + d
    if kind in ("url", "domain"):
        h = urlparse(v if "://" in v else "http://" + v).netloc.lower()
        return h[4:] if h.startswith("www.") else h
    if kind in ("telegram", "social", "handle"):
        return "@" + re.split(r"[/@]", v)[-1].lower()
    if kind == "location":
        return CITY_ALIAS.get(v.lower(), v.lower())
    if kind == "fee":
        return v.replace(",", "").lstrip("0")
    if kind == "wallet":
        return v.lower() if v.startswith("0x") else v
    return re.sub(r"\s+", " ", v).lower() if kind != "ifsc" else v.upper()


def extract(text):
    out, spans, seen = [], [], set()

    def add(kind, klass, s, e, exclusive):
        while e > s and text[e - 1] in ".,;:!?) ":
            e -= 1
        while s < e and text[s] == " ":
            s += 1
        val = text[s:e]
        key = (kind, normalize(kind, val))
        if not val or key in seen or (exclusive and any(s < b and a < e for a, b in spans)):
            return
        seen.add(key)
        if exclusive:
            spans.append((s, e))
        out.append(dict(type=kind, klass=klass, value=val, normalized=key[1], start=s, end=e, source="rule"))

    for kind, klass, rx, g in SPECS:
        for m in rx.finditer(text):
            v = m.group(g)
            if kind in ("name", "person") and v.split()[0] in NOT_NAMES:
                continue
            if kind == "handle" and re.search(r"[\w.]$", text[:m.start()]):
                continue
            add(kind, klass, *m.span(g), exclusive=kind != "offer")
    if FEE_CONTEXT.search(text):
        for m in FEE.finditer(text):
            add("fee", "claim", *m.span(1), exclusive=False)
    return out


def ground(text, items):
    """Keep only model suggestions whose exact words occur in the message; anything else is discarded."""
    out = []
    for i in items or []:
        kind, val = str(i.get("type", "")), str(i.get("value", "")).strip()
        if kind not in ("name", "person", "company", "location", "offer") or len(val) < 2:
            continue
        pos = text.lower().find(val.lower())
        if pos >= 0:
            v = text[pos:pos + len(val)]
            out.append(dict(type=kind, klass="claim", value=v, normalized=normalize(kind, v), start=pos, end=pos + len(val), source="model"))
    return out


HINDI = re.compile(r"[\u0900-\u097F]")
HINGLISH = re.compile(r"\b(hai|haan|nahi|nahin|kya|aap|aapka|karo|kijiye|bhejo|paisa|paise|kaise|mera|mujhe|abhi|jaldi|bhai|kitna|kab|kahan|ghar|baithe|milega|karna|hoga|se|ka)\b", re.I)


def language(text):
    if HINDI.search(text):
        return "hi"
    return "hinglish" if len(HINGLISH.findall(text)) >= 2 else "en"
