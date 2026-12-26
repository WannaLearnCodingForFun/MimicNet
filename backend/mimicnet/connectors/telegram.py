import asyncio
import os

import httpx

from .base import Connector, SendError

API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")


class Telegram(Connector):
    """Official Bot API with long polling, so it needs no public address."""
    name, label = "telegram", "Telegram"
    needs = (("telegram_token", "Bot token from @BotFather"),)
    supports = ("Receive messages", "Send replies", "Photos and voice notes", "Delivery confirmation")
    limits = "A bot cannot message first: the other person must open the chat. The Bot API gives no older history."
    task = None

    def _url(self, method):
        return f"{API}/bot{self.svc.sec.get('telegram_token')}/{method}"

    async def _call(self, method, _wait=15, **data):
        try:
            async with httpx.AsyncClient(timeout=_wait) as c:
                r = (await c.post(self._url(method), json=data)).json()
        except (httpx.HTTPError, ValueError) as e:
            raise SendError(f"Telegram could not be reached ({type(e).__name__}).") from None   # never leak the token in the URL
        if not r.get("ok"):
            raise SendError(f"Telegram refused: {r.get('description', 'unknown error')}")
        return r["result"]

    async def connect(self):
        await self.close()
        if self.missing():
            self.state, self.reason, self.account = "Pending Approval", "Missing: " + ", ".join(self.missing()), ""
            return
        try:
            me = await self._call("getMe")
            self.state, self.reason, self.account = "Connected", "Receiving by long polling.", "@" + me["username"]
            self.task = asyncio.create_task(self._poll())
        except SendError as e:
            self.state, self.reason, self.account = "Error", str(e), ""

    async def close(self):
        if self.task:
            self.task.cancel()
            self.task = None

    async def _poll(self):
        offset = 0
        while True:
            try:
                for u in await self._call("getUpdates", _wait=40, offset=offset, timeout=25, allowed_updates=["message"]):
                    offset = u["update_id"] + 1
                    if u.get("message"):
                        await self._message(u["message"])
                if self.state != "Connected":
                    self.state, self.reason = "Connected", "Receiving by long polling."
            except SendError as e:
                self.state, self.reason = "Error", str(e)
                await asyncio.sleep(5)

    async def _message(self, m):
        if m["chat"]["type"] != "private":
            return
        blob, name, kind = None, None, None
        f = (m.get("photo") or [None])[-1] or m.get("voice") or m.get("document")
        if f:
            kind = "image" if m.get("photo") else "voice" if m.get("voice") else "file"
            name = (m.get("document") or {}).get("file_name") or {"image": "photo.jpg", "voice": "voice.ogg"}.get(kind, "file")
            if f.get("file_size", 0) <= 20_000_000:
                try:
                    info = await self._call("getFile", file_id=f["file_id"])
                    async with httpx.AsyncClient(timeout=60) as c:
                        r = await c.get(f"{API}/file/bot{self.svc.sec.get('telegram_token')}/{info['file_path']}")
                        blob = r.content if r.status_code == 200 else None
                except (SendError, httpx.HTTPError):
                    blob = None
        u = m.get("from", {})
        await self.svc.incoming("telegram", str(m["chat"]["id"]), "@" + u["username"] if u.get("username") else u.get("first_name", "unknown"),
                                m.get("text") or m.get("caption") or "", str(m["message_id"]), str(m["date"]), blob, name, kind)

    async def send(self, conv, text):
        if not conv["peer_id"]:
            raise SendError("Telegram bots cannot message first. Ask the test participant to open the chat with the bot.")
        return str((await self._call("sendMessage", chat_id=conv["peer_id"], text=text))["message_id"])
