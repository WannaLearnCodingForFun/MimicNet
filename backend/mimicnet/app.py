import asyncio
import hmac
import json
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field

from . import config, demo, extraction, media, reports
from .connectors.meta import dispatch, valid_signature
from .persona import GOALS
from .service import Bad, Service

svc: Service = None


@asynccontextmanager
async def life(app):
    global svc
    svc = app.state.svc = Service()
    async with AsyncSqliteSaver.from_conn_string(str(config.DATA / "checkpoints.db")) as cp:
        await svc.open(cp)
        yield
        await svc.close()


app = FastAPI(title="MimicNet", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(Bad)
async def bad(_, e):
    return JSONResponse({"detail": str(e)}, 400)


@app.middleware("http")
async def headers(req, nxt):
    r = await nxt(req)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                      "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; connect-src 'self' ws: wss:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})
    return r


def role(req: Request):
    r = svc.sec.sessions.get(req.cookies.get("mimicnet", ""))
    if not r:
        raise HTTPException(401, "Sign in with an access code.")
    return r


def officer(r=Depends(role)):
    if r != "investigator":
        raise HTTPException(403, "Your access is view-only.")
    return r


class Login(BaseModel):
    code: str


@app.post("/api/login")
async def login(b: Login, res: Response):
    sid, r = svc.sec.login(b.code.strip())
    if not sid:
        await asyncio.sleep(.5)
        raise HTTPException(401, "That access code is not valid. It is printed in the terminal when MimicNet starts.")
    res.set_cookie("mimicnet", sid, httponly=True, samesite="strict")
    svc.db.audit(r, "signed in")
    return {"role": r}


@app.post("/api/logout")
def logout(req: Request, res: Response):
    svc.sec.sessions.pop(req.cookies.get("mimicnet", ""), None)
    res.delete_cookie("mimicnet")
    return {}


@app.get("/api/state")
async def state(r=Depends(role)):
    ai = await svc.llm.available()
    inbox = svc.db.all("SELECT id,platform,peer_name,created_at FROM conversations WHERE case_id IS NULL ORDER BY id DESC")
    return dict(role=r, ai=dict(on=ai, model=svc.llm.model, note=svc.llm.error), goals=GOALS,
                cases=svc.db.all("SELECT c.*, (SELECT COUNT(*) FROM conversations x WHERE x.case_id=c.id) conversations, (SELECT COUNT(*) FROM conversations x WHERE x.case_id=c.id AND status='pending') waiting FROM cases c ORDER BY id DESC"),
                platforms=[c.status() for c in svc.connectors.values()], inbox=inbox, sites=config.AUTHORIZED_SITES,
                scenarios={k: [dict(label=a, text=b) for a, b in v] for k, v in demo.LINES.items()})


@app.get("/api/cases/{cid}")
def case(cid: int, r=Depends(role)):
    d = reports.dossier(svc, cid)
    if not d:
        raise HTTPException(404, "That case does not exist.")
    ids = [c["id"] for c in d["conversations"]]
    q = ",".join("?" * len(ids)) or "NULL"
    d["approvals"] = [{**a, "payload": json.loads(a["payload"])} for a in svc.db.all(f"SELECT * FROM approvals WHERE status='pending' AND conv_id IN ({q}) ORDER BY id DESC", *ids)]
    d["was_paused"] = bool(svc.db.one(f"SELECT 1 FROM audit WHERE action='conversation paused' AND actor='investigator' AND target IN ({q})", *[f"conversation {i}" for i in ids]))
    d["alerts"] = svc.db.all(f"SELECT * FROM alerts WHERE conv_id IN ({q}) ORDER BY id DESC LIMIT 60", *ids)
    return d


class CaseIn(BaseModel):
    ref: str = Field(max_length=60)
    title: str = Field(max_length=200)
    category: str = ""
    background: str = Field("", max_length=4000)
    previous_refs: str = ""
    leads: str = Field("", max_length=2000)


@app.post("/api/cases")
def new_case(b: CaseIn, r=Depends(officer)):
    return {"id": svc.create_case(r, **b.model_dump())}


@app.post("/api/demo")
def load_demo(r=Depends(officer)):
    return {"id": demo.load(svc, r)}


class ConvIn(BaseModel):
    platform: str
    mode: str = "live"
    peer_name: str = Field("", max_length=120)
    url: str = ""
    opening: str = Field("", max_length=400)
    objective: str = Field("", max_length=600)


@app.post("/api/cases/{cid}/conversations")
def new_conv(cid: int, b: ConvIn, r=Depends(officer)):
    return {"id": svc.create_conv(r, cid, **b.model_dump())}


class Approve(BaseModel):
    objective: str = Field(max_length=600)
    goals: list[str]
    max_turns: int = 15
    allow_honeytokens: bool = False
    opening: str = Field("", max_length=400)


@app.post("/api/conversations/{cid}/approve")
async def approve(cid: int, b: Approve, r=Depends(officer)):
    await svc.approve(r, cid, **b.model_dump())
    return {}


class Attach(BaseModel):
    case_id: int


@app.post("/api/conversations/{cid}/attach")
def attach(cid: int, b: Attach, r=Depends(officer)):
    svc.attach(r, cid, b.case_id)
    return {}


@app.post("/api/conversations/{cid}/control/{action}")
async def control(cid: int, action: str, r=Depends(officer)):
    await svc.control(r, cid, action)
    return {}


class Text(BaseModel):
    text: str = Field(max_length=2000)


@app.post("/api/conversations/{cid}/send")
async def send(cid: int, b: Text, r=Depends(officer)):
    if not b.text.strip():
        raise Bad("Write a message first.")
    if svc.conv(cid)["status"] == "active":
        raise Bad("Take over the conversation before writing in it.")
    if not await svc.send(cid, b.text.strip(), r):
        raise Bad("The message was not delivered. See the alert for the reason.")
    return {}


@app.post("/api/conversations/{cid}/simulate")
async def simulate(cid: int, text: str = Form(""), file: UploadFile | None = File(None), r=Depends(officer)):
    """Plays the other side of a simulated conversation. Refused for live ones."""
    if svc.conv(cid)["mode"] != "simulated":
        raise Bad("Only simulated conversations can be played from here.")
    if svc.conv(cid)["status"] not in ("active", "paused", "manual"):
        raise Bad("Approve the engagement first.")
    blob = await file.read(media.MAX + 1) if file else None
    if blob and len(blob) > media.MAX:
        raise Bad("Files can be up to 20 MB.")
    if not text.strip() and not blob:
        raise Bad("Write a message or attach a file.")
    t = (file.content_type or "") if file else ""
    await svc.incoming_for(cid, text.strip()[:4000], blob=blob, fname=file.filename if file else None, kind="image" if t.startswith("image/") else "voice" if t.startswith("audio/") else "file" if blob else None)
    return {}


class Decide(BaseModel):
    text: str | None = Field(None, max_length=2000)


@app.post("/api/approvals/{aid}")
async def decide(aid: int, b: Decide, r=Depends(officer)):
    await svc.decide(r, aid, b.text)
    return {}


class Review(BaseModel):
    status: str
    corrected: str | None = None
    remarks: str | None = Field(None, max_length=1000)


@app.post("/api/review/{table}/{rid}")
def review(table: str, rid: int, b: Review, r=Depends(officer)):
    svc.review(r, table, rid, b.status, b.corrected, b.remarks)
    return {}


@app.post("/api/conversations/{cid}/honeytoken/{kind}")
def token(cid: int, kind: str, r=Depends(officer)):
    if kind not in ("link", "email"):
        raise Bad("Unknown honeytoken type.")
    return {"value": svc.issue_token(r, cid, kind)}


@app.post("/api/cases/{cid}/remarks")
def remark(cid: int, b: Text, r=Depends(officer)):
    if not b.text.strip():
        raise Bad("Write a remark first.")
    svc.db.insert("remarks", case_id=cid, text=b.text.strip(), actor=r, ts=reports.now())
    svc.db.audit(r, "remark added", f"case {cid}")
    svc.notify()
    return {}


class Intel(BaseModel):
    ref: str
    type: str
    value: str
    note: str = ""


@app.post("/api/intel")
def intel(b: Intel, r=Depends(officer)):
    if b.type not in extraction.HARD or not b.value.strip() or not b.ref.strip():
        raise Bad("An intelligence record needs a reference, a type and a value.")
    svc.db.insert("intel", ref=b.ref.strip(), type=b.type, value=b.value.strip(), normalized=extraction.normalize(b.type, b.value), note=b.note)
    svc.db.audit(r, "intelligence record added", b.ref)
    return {}


class Creds(BaseModel):
    values: dict[str, str]


@app.post("/api/platforms/{name}")
async def creds(name: str, b: Creds, r=Depends(officer)):
    c = svc.connectors.get(name)
    if not c:
        raise Bad("Unknown platform.")
    ok = {k for k, _ in c.needs}
    for k, v in b.values.items():
        if k in ok and v.strip():
            svc.sec.put(k, v.strip())
    svc.db.audit(r, "platform credentials saved", name, {"fields": sorted(k for k in b.values if k in ok)})
    await c.connect()
    svc.notify()
    return c.status()


@app.delete("/api/platforms/{name}")
async def forget(name: str, r=Depends(officer)):
    c = svc.connectors.get(name)
    if not c:
        raise Bad("Unknown platform.")
    for k, _ in c.needs:
        svc.sec.drop(k)
    svc.db.audit(r, "platform disconnected", name)
    await c.connect()
    svc.notify()
    return c.status()


@app.post("/api/cases/{cid}/export/{kind}")
def export(cid: int, kind: str, r=Depends(officer)):
    if kind not in ("pdf", "csv", "xlsx", "json") or not svc.db.one("SELECT 1 FROM cases WHERE id=?", cid):
        raise Bad("Unknown export.")
    return reports.export(svc, r, cid, kind)


@app.get("/api/exports/{name}")
def get_export(name: str, r=Depends(role)):
    if not svc.db.one("SELECT 1 FROM exports WHERE file=?", name):
        raise HTTPException(404)
    return FileResponse(config.EXPORTS / name, filename=name)


@app.get("/api/vault/{name}")
def vault(name: str, r=Depends(role)):
    p = config.VAULT / name
    if "/" in name or "\\" in name or not p.is_file():
        raise HTTPException(404)
    image = p.suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif")
    return FileResponse(p, headers={} if image else {"Content-Disposition": "attachment"})


@app.get("/api/audit")
def audit(r=Depends(role)):
    return svc.db.all("SELECT * FROM audit ORDER BY id DESC LIMIT 300")


@app.get("/api/verify")
def verify(r=Depends(role)):
    return svc.db.verify()


@app.websocket("/api/events")
async def events(ws: WebSocket):
    if ws.cookies.get("mimicnet", "") not in svc.sec.sessions:
        return await ws.close(4401)
    await ws.accept()
    q = asyncio.Queue()
    svc.listeners.add(q)

    async def drain():   # notices a closed tab
        while True:
            await ws.receive_text()
    d = asyncio.create_task(drain())
    try:
        while not d.done():
            try:
                await ws.send_json(await asyncio.wait_for(q.get(), 20))
            except asyncio.TimeoutError:
                await ws.send_json(-1)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        d.cancel()
        svc.listeners.discard(q)


# --- public endpoints -------------------------------------------------------
@app.get("/webhooks/meta")
def meta_verify(req: Request):
    q, want = req.query_params, svc.sec.get("meta_verify_token")
    if q.get("hub.mode") == "subscribe" and want and hmac.compare_digest(q.get("hub.verify_token", "").encode(), want.encode()):
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(403)


@app.post("/webhooks/meta")
async def meta_hook(req: Request):
    body = await req.body()
    if not valid_signature(svc.sec.get("meta_app_secret"), body, req.headers.get("x-hub-signature-256")):
        raise HTTPException(403)
    await dispatch(svc, json.loads(body))
    return {}


@app.get("/t/{slug}")
def honey(slug: str, req: Request):
    svc.token_opened(slug, req.headers.get("user-agent", ""))
    return HTMLResponse("<!doctype html><title>Page not available</title><p style='font:16px sans-serif;padding:3rem'>This page is not available right now.</p>")


if config.STATIC.exists():
    app.mount("/", StaticFiles(directory=config.STATIC, html=True))
