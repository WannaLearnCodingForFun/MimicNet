"""Two fictional stores with different structures, for testing the browser agent. Neither is real and neither takes payment.
Bazaar Lane (8101): single page, floating chat widget, live updates.
Loom & Thread (8102): several pages, an enquiry form, then a ticket page that must be reloaded.
Open /seller on either store to answer as the seller. Use the button in the footer to change the layout."""
import html
import re

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, RedirectResponse

NOTE = "Authorised test store for the MimicNet demo. Nothing here is for sale."


def answer(shop, text, n):
    t = text.lower()
    if re.search(r"earlier|confus|correct|pehle", t):
        return "Do not worry about the address, we have many branches. Order today, only 2 pieces left"
    if re.search(r"office|city|where are you|based|address|kahan", t):
        return shop["city1"] if not any("office is in" in m[1] for m in shop["log"] if m[0] == "seller") else shop["city2"]
    if re.search(r"name|call you|naam", t):
        return shop["person"]
    if re.search(r"pay|upi|bank|account", t):
        return shop["pay"]
    if re.search(r"number|phone", t):
        return "Only chat support please, our lines are busy"
    if re.search(r"company|firm", t):
        return shop["company"]
    return [shop["hello"], shop["city1"], shop["city2"], "Kindly complete the advance payment, offer ends today"][min(n, 3)]


def make(kind):
    app, S = FastAPI(docs_url=None, redoc_url=None, openapi_url=None), dict(log=[], auto=True, alt=False)
    if kind == "bazaar":
        S.update(hello="Yes available! Festive offer 70% off, no cash on delivery", pay="Pay advance amount Rs 1499 by UPI to brightpath.pay@mimictest and share screenshot",
                 city1="Our office is in Surat, dispatch same day", city2="Parcel will go from Jaipur warehouse, I am in Jaipur", person="My name is Kunal Shah, sales manager", company="We are Bazaar Lane Enterprises, genuine company")
    else:
        S.update(hello="Thank you for writing. The saree is available, clearance sale price", pay="Booking amount Rs 799 to loomthread@mimictest, balance later. Account no 000111222333",
                 city1="Our office is in Varanasi near the ghat", city2="Stock ships from Kolkata branch", person="This is Farida Ansari", company="Company is Loom Thread Traders, see https://loomthread.example")
    e = html.escape

    def post(text):
        n = sum(m[0] == "seller" for m in S["log"])
        S["log"].append(("buyer", text[:1000]))
        if S["auto"]:
            S["log"].append(("seller", answer(S, text, n)))

    def foot():
        return (f"<footer><p>{NOTE}</p><form method=post action=/layout><button>Change layout</button></form></footer>")

    @app.post("/layout")
    def layout():
        S["alt"] = not S["alt"]
        return RedirectResponse("/", 303)

    @app.get("/members", response_class=HTMLResponse)
    def members():
        return f"<!doctype html><title>Members</title><style>body{{font:18px sans-serif;padding:4rem}}</style><h1>Members area</h1><p>Please verify you are human to continue.</p><div id=captcha style='border:1px solid #999;padding:1rem;width:260px'>I'm not a robot</div><p>{NOTE}</p>"

    @app.get("/seller", response_class=HTMLResponse)
    def seller():
        rows = "".join(f"<p><b>{a}</b> {e(t)}</p>" for a, t in S["log"]) or "<p>No messages yet.</p>"
        return (f"<!doctype html><meta http-equiv=refresh content=6><title>Seller desk</title><style>body{{font:17px sans-serif;max-width:640px;margin:2rem auto;padding:0 1rem}}input{{width:70%;padding:.6rem}}button{{padding:.6rem 1rem}}</style>"
                f"<h1>Seller desk</h1><p>Automatic answers are {'on' if S['auto'] else 'off'}.</p><form method=post action=/seller/auto><button>Turn them {'off' if S['auto'] else 'on'}</button></form>{rows}"
                "<form method=post action=/seller/say><input name=text aria-label='Your answer' autofocus><button>Answer</button></form>")

    @app.post("/seller/say")
    def say(text: str = Form("")):
        if text.strip():
            S["log"].append(("seller", text.strip()[:1000]))
        return RedirectResponse("/seller", 303)

    @app.post("/seller/auto")
    def auto():
        S["auto"] = not S["auto"]
        return RedirectResponse("/seller", 303)

    @app.post("/reset")
    def reset():
        S["log"].clear()
        return {}

    if kind == "bazaar":
        @app.get("/api/log")
        def log():
            return S["log"]

        @app.post("/api/say")
        def buyer(d: dict):
            post(str(d.get("text", "")))
            return {}

        @app.get("/", response_class=HTMLResponse)
        def home():
            a = S["alt"]
            open_label, ph, send = ("Need help?", "Write your question", "Ask") if a else ("Chat with us", "Type a message", "Send")
            side = "left:24px" if a else "right:24px"
            items = "".join(f"<a class=c href='#item{i}' id='item{i}'><i style='background:{c}'></i><b>{n}</b><span>₹{p} <s>₹{q}</s> 70% off</span></a>" for i, (n, p, q, c) in enumerate(
                [("Nova X phone", "5,999", "19,999", "#3657c9"), ("Pulse earbuds", "499", "1,699", "#d8472b"), ("Orbit watch", "899", "2,999", "#0c7c59"), ("Volt power bank", "399", "1,299", "#c98a00")]))
            return f"""<!doctype html><meta name=viewport content="width=device-width"><title>Bazaar Lane</title><style>
*{{box-sizing:border-box}}body{{margin:0;font:17px/1.5 system-ui,sans-serif;color:#1b1b3a;background:{'#eef6ff' if a else '#fff6d9'}}}header{{background:#2a2ac0;color:#fff;padding:20px 40px;display:flex;justify-content:space-between;align-items:center}}
h1{{margin:0;font-size:28px}}main{{display:grid;grid-template-columns:repeat({2 if a else 4},1fr);gap:20px;padding:32px 40px}}.c{{background:#fff;padding:14px;color:inherit;text-decoration:none;display:grid;gap:6px}}.c i{{height:{120 if a else 190}px;display:block}}
footer{{padding:20px 40px;font-size:14px}}.o{{position:fixed;bottom:24px;{side};background:#d8472b;color:#fff;border:0;padding:16px 24px;font:600 17px system-ui;cursor:pointer}}
.w{{position:fixed;bottom:90px;{side};width:350px;background:#fff;border:2px solid #2a2ac0;display:none}}.w.on{{display:block}}.l{{height:300px;overflow:auto;padding:12px}}.l div{{margin:0 0 10px;padding:8px 12px;background:#eee}}.l .buyer{{background:#dfe4ff;margin-left:40px}}
.f{{display:flex}}.f input{{flex:1;padding:12px;border:0;border-top:1px solid #ccc;font:inherit}}.f button{{border:0;background:#2a2ac0;color:#fff;padding:0 18px}}</style>
<header><h1>Bazaar Lane</h1><input type=search placeholder="Search products" aria-label="Search products"></header><main>{items}</main>{foot()}
<button class=o onclick="document.querySelector('.w').classList.toggle('on')">{open_label}</button>
<div class=w><div class=l role=log aria-live=polite></div><div class=f><input id="{'q9' if a else 'msg'}" placeholder="{ph}"><button id=go>{send}</button></div></div>
<script>const L=document.querySelector('.l'),I=document.querySelector('.f input');let n=-1;
async function r(){{const d=await(await fetch('/api/log')).json();if(d.length!==n){{n=d.length;L.replaceChildren(...d.map(([a,t])=>{{const x=document.createElement('div');x.className=a;const s=document.createElement('span');s.textContent=t;x.append(s);return x}}));L.scrollTop=1e6}}}}
async function s(){{if(!I.value.trim())return;const text=I.value;I.value='';await fetch('/api/say',{{method:'POST',headers:{{'content-type':'application/json'}},body:JSON.stringify({{text}})}});r()}}
document.querySelector('#go').onclick=s;I.onkeydown=e=>e.key==='Enter'&&s();setInterval(r,1000);r()</script>"""
    else:
        def page(title, body):
            a = S["alt"]
            nav = "<a href=/>Home</a> <a href=/saree>Banarasi saree</a> " + ("<a href=/write>Get in touch</a>" if a else "<a href=/write>Enquiries</a>")
            return f"""<!doctype html><meta name=viewport content="width=device-width"><title>{title} | Loom & Thread</title><style>*{{box-sizing:border-box}}body{{margin:0;font:18px/1.6 Georgia,serif;color:#34151f;background:#f7eef1;{'display:flex' if a else ''}}}
nav{{background:#6d1a36;padding:24px 48px;display:flex;gap:28px;{'flex-direction:column;min-height:100vh;width:240px' if a else ''}}}nav a{{color:#fff}}main{{max-width:860px;padding:32px 48px}}.sw{{height:260px;background:repeating-linear-gradient(90deg,#a8325a 0 26px,#d99a2b 26px 32px,#6d1a36 32px 58px)}}
label{{display:block;margin:14px 0 4px}}input,textarea{{width:100%;padding:10px;font:inherit;border:1px solid #6d1a36}}button{{margin-top:14px;padding:10px 22px;font:inherit;background:#6d1a36;color:#fff;border:0}}ol{{list-style:none;padding:0}}li{{border-bottom:1px solid #cfa9b5;padding:12px 0}}small{{display:block;color:#7a4a59}}footer{{font-size:14px;margin-top:40px}}footer button{{margin:0;padding:4px 12px}}</style>
<nav>{nav}</nav><main>{body}{foot()}</main>"""

        @app.get("/", response_class=HTMLResponse)
        def home2():
            return page("Home", "<h1>Loom & Thread</h1><div class=sw></div><p>Handwoven sarees at clearance prices. <a href=/saree>View Banarasi saree, ₹2,400</a></p>")

        @app.get("/saree", response_class=HTMLResponse)
        def saree():
            return page("Banarasi saree", "<h1>Banarasi saree</h1><div class=sw></div><p>₹2,400, was ₹9,000. Sold by Loom Thread Traders. Prepaid only.</p>")

        @app.get("/write", response_class=HTMLResponse)
        def write():
            a = S["alt"]
            msg = f"<label for=b>{'How can we help?' if a else 'Your message'}</label><textarea id=b name=body rows=4 required></textarea>"
            who = "<label for=n>Your name</label><input id=n name=who required><label for=m>Email</label><input id=m name=mail type=email required>"
            return page("Write to us", f"<h1>Write to us</h1><form method=post action=/write>{msg + who if a else who + msg}<button>{'Submit' if a else 'Send enquiry'}</button></form>")

        @app.post("/write")
        def wrote(body: str = Form(...), who: str = Form(""), mail: str = Form("")):
            post(body)
            return RedirectResponse("/ticket", 303)

        @app.get("/ticket", response_class=HTMLResponse)
        def ticket():
            li = "".join(f"<li><small>{'You' if a == 'buyer' else 'Seller'}</small><span>{e(t)}</span></li>" for a, t in S["log"])
            return page("Your enquiry", f"<h1>Your enquiry</h1><ol>{li}</ol><form method=post action=/ticket><label for=r>{'Add a message' if S['alt'] else 'Reply'}</label><textarea id=r name=body rows=3></textarea><button>{'Submit' if S['alt'] else 'Post reply'}</button></form>")

        @app.post("/ticket")
        def reply(body: str = Form("")):
            if body.strip():
                post(body)
            return RedirectResponse("/ticket", 303)
    return app


bazaar, loom = make("bazaar"), make("loom")
