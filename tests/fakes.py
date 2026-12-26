"""Local stand-ins for Telegram, Meta, X and Ollama, for contract tests only. They are never used by the app itself."""
import json

from fastapi import FastAPI, Request

app = FastAPI()
S = dict(updates=[], sent=[], n=100, plans=[], graph=[], prompts=[])


@app.post("/bot{token}/{method}")
async def telegram(token: str, method: str, r: Request):
    b = await r.json()
    if token != "good:token":
        return {"ok": False, "description": "Unauthorized"}
    if method == "getMe":
        return {"ok": True, "result": {"id": 1, "username": "mimic_test_bot"}}
    if method == "getUpdates":
        import asyncio
        for _ in range(20):
            out = [u for u in S["updates"] if u["update_id"] >= b["offset"]]
            if out:
                return {"ok": True, "result": out}
            await asyncio.sleep(.1)
        return {"ok": True, "result": []}
    if method == "sendMessage":
        S["n"] += 1
        S["sent"].append(b)
        return {"ok": True, "result": {"message_id": S["n"]}}


@app.post("/push")
async def push(r: Request):
    b = await r.json()
    S["n"] += 1
    S["updates"].append({"update_id": S["n"], "message": {"message_id": S["n"], "date": 1, "chat": {"id": 777, "type": "private"}, "from": {"username": "tester"}, "text": b["text"]}})
    return {}


@app.get("/api/tags")
def tags():
    return {"models": [{"name": "fake:latest"}]}


@app.post("/api/chat")
async def chat(r: Request):
    b = await r.json()
    S["prompts"].append(b)
    if "items" in b["format"]["properties"]:
        out = {"items": [{"type": "name", "value": "Zoya"}, {"type": "company", "value": "Invented Words Ltd"}]}
    else:
        out = S["plans"].pop(0) if S["plans"] else {"understood": "u", "strategy": "s", "goal": "none", "reply": "Okay, tell me more.", "needs_human": False}
    return {"message": {"content": json.dumps(out)}}


@app.post("/plans")
async def plans(r: Request):
    S["plans"] = await r.json()
    return {}


@app.get("/seen")
def seen():
    return S


@app.api_route("/{ver}/me", methods=["GET"])
def me(ver: str):
    return {"id": "9", "name": "Test Page", "username": "test"}


@app.post("/{ver}/me/messages")
async def meta_send(ver: str, r: Request):
    S["graph"].append(await r.json())
    return {"message_id": f"mid.{len(S['graph'])}"}
