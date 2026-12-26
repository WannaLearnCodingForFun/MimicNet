import asyncio
import os

import httpx

from .base import Connector, SendError

API = os.environ.get("X_API", "https://api.x.com")


class X(Connector):
    name, label = "x", "X (Twitter)"
    needs = (("x_token", "OAuth 2.0 user access token (dm.read, dm.write)"),)
    supports = ("Receive messages (polling)", "Send replies")
    limits = "Direct message access depends on your X developer plan. Encrypted chats are not available through the API."
    task, me = None, None

    async def _req(self, method, path, **kw):
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.request(method, API + path, headers={"Authorization": "Bearer " + self.svc.sec.get("x_token")}, **kw)
                d = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise SendError(f"X could not be reached ({type(e).__name__}).") from None
        if r.status_code >= 400:
            raise SendError(f"X refused: {d.get('detail') or d.get('title') or r.status_code}")
        return d

    async def connect(self):
        await self.close()
        if self.missing():
            self.state, self.reason, self.account = "Pending Approval", "Missing: " + ", ".join(self.missing()), ""
            return
        try:
            u = (await self._req("GET", "/2/users/me"))["data"]
            await self._req("GET", "/2/dm_events", params={"max_results": 5})
            self.me, self.account = u["id"], "@" + u["username"]
            self.state, self.reason = "Connected", "Checking for new messages every 60 seconds."
            self.task = asyncio.create_task(self._poll())
        except SendError as e:
            self.state, self.reason = ("Restricted" if self.account else "Error"), str(e)

    async def close(self):
        if self.task:
            self.task.cancel()
            self.task = None

    async def _poll(self):
        while True:
            try:
                d = await self._req("GET", "/2/dm_events", params={"max_results": 50, "event_types": "MessageCreate",
                                    "dm_event.fields": "id,text,sender_id,created_at", "expansions": "sender_id"})
                names = {u["id"]: "@" + u["username"] for u in d.get("includes", {}).get("users", [])}
                for m in reversed(d.get("data", [])):
                    if m.get("sender_id") != self.me:
                        await self.svc.incoming("x", m["sender_id"], names.get(m["sender_id"], m["sender_id"]), m.get("text", ""), m["id"], m.get("created_at"))
            except SendError as e:
                self.reason = str(e)
            await asyncio.sleep(60)

    async def send(self, conv, text):
        if not conv["peer_id"]:
            raise SendError("The participant must message the connected X account first.")
        return (await self._req("POST", f"/2/dm_conversations/with/{conv['peer_id']}/messages", json={"text": text}))["data"]["dm_event_id"]
