"""Messenger, Instagram and WhatsApp through Meta's official APIs. Receiving uses one signed webhook."""
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import httpx

from .. import config
from .base import Connector, SendError

VER = os.environ.get("GRAPH_VERSION", "v24.0")
GRAPH = os.environ.get("GRAPH_API", "https://graph.facebook.com")
IG = os.environ.get("INSTAGRAM_API", "https://graph.instagram.com")


def valid_signature(secret, body, header):
    if not secret or not header:
        return False
    return hmac.compare_digest("sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), header)


class Meta(Connector):
    supports = ("Receive messages (signed webhook)", "Send replies", "Attachment references", "24-hour window check")
    base, token_key = GRAPH, ""

    def probe(self):
        return f"{self.base}/{VER}/me", {"fields": "id,name"}

    async def _req(self, method, url, **kw):
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.request(method, url, headers={"Authorization": "Bearer " + self.svc.sec.get(self.token_key)}, **kw)
                d = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise SendError(f"{self.label} could not be reached ({type(e).__name__}).") from None
        if r.status_code >= 400:
            raise SendError(f"{self.label} refused: {d.get('error', {}).get('message', r.status_code)}")
        return d

    async def connect(self):
        if self.missing():
            self.state, self.reason, self.account = "Pending Approval", "Missing: " + ", ".join(self.missing()), ""
            return
        url, params = self.probe()
        try:
            d = await self._req("GET", url, params=params)
        except SendError as e:
            self.state, self.reason, self.account = "Error", str(e), ""
            return
        self.account = d.get("name") or d.get("username") or d.get("display_phone_number") or d.get("id", "")
        if config.PUBLIC_URL.startswith("https://"):
            self.state, self.reason = "Connected", f"Webhook address: {config.PUBLIC_URL}/webhooks/meta"
        else:
            self.state, self.reason = "Restricted", "The token works, but receiving needs PUBLIC_URL set to an https address for the webhook."

    def check_window(self, conv):
        if not conv["peer_id"]:
            raise SendError(f"{self.label} needs the other person to message first.")
        last = self.svc.db.one("SELECT ts FROM messages WHERE conv_id=? AND direction='in' ORDER BY id DESC LIMIT 1", conv["id"])
        if not last or datetime.now(timezone.utc) - datetime.fromisoformat(last["ts"]) > timedelta(hours=24):
            raise SendError(f"{self.label}'s 24-hour reply window is closed. Wait for a new message.")

    async def send(self, conv, text):
        self.check_window(conv)
        d = await self._req("POST", f"{self.base}/{VER}/me/messages",
                            json={"recipient": {"id": conv["peer_id"]}, "messaging_type": "RESPONSE", "message": {"text": text}})
        return d.get("message_id")


class Messenger(Meta):
    name, label, token_key = "messenger", "Facebook Messenger", "messenger_token"
    needs = (("messenger_token", "Page access token"), ("meta_app_secret", "Meta app secret"), ("meta_verify_token", "Webhook verify token (you choose it)"))
    limits = "Without App Review, only people with a role on your Meta app can take part. Replies must be sent within 24 hours."


class Instagram(Meta):
    name, label, token_key, base = "instagram", "Instagram", "instagram_token", IG
    needs = (("instagram_token", "Instagram user access token"), ("meta_app_secret", "Meta app secret"), ("meta_verify_token", "Webhook verify token (you choose it)"))
    limits = "Needs a professional Instagram account. Testers need a role on your Meta app. Replies must be sent within 24 hours."

    def probe(self):
        return f"{self.base}/{VER}/me", {"fields": "user_id,username"}

    async def send(self, conv, text):
        self.check_window(conv)
        return (await self._req("POST", f"{self.base}/{VER}/me/messages", json={"recipient": {"id": conv["peer_id"]}, "message": {"text": text}})).get("message_id")


class WhatsApp(Meta):
    name, label, token_key = "whatsapp", "WhatsApp", "whatsapp_token"
    needs = (("whatsapp_token", "Cloud API access token"), ("whatsapp_phone_id", "Phone number ID"), ("meta_app_secret", "Meta app secret"),
             ("meta_verify_token", "Webhook verify token (you choose it)"))
    supports = Meta.supports + ("Photo and voice download",)
    limits = "Meta restricts general-purpose AI assistants on this platform. Confirm that your use is permitted before going live."

    def probe(self):
        return f"{self.base}/{VER}/{self.svc.sec.get('whatsapp_phone_id')}", {"fields": "id,display_phone_number"}

    async def send(self, conv, text):
        self.check_window(conv)
        d = await self._req("POST", f"{self.base}/{VER}/{self.svc.sec.get('whatsapp_phone_id')}/messages",
                            json={"messaging_product": "whatsapp", "to": conv["peer_id"], "type": "text", "text": {"body": text}})
        return d["messages"][0]["id"]

    async def media(self, mid):
        try:
            d = await self._req("GET", f"{self.base}/{VER}/{mid}")
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.get(d["url"], headers={"Authorization": "Bearer " + self.svc.sec.get(self.token_key)})
                return r.content if r.status_code == 200 and len(r.content) <= 20_000_000 else None
        except (SendError, KeyError, httpx.HTTPError):
            return None


async def dispatch(svc, d):
    """Turn a verified webhook body into common events."""
    for e in d.get("entry", []):
        if d.get("object") == "whatsapp_business_account":
            for ch in e.get("changes", []):
                v = ch.get("value", {})
                names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in v.get("contacts", [])}
                for m in v.get("messages", []):
                    t, blob = m.get("type"), None
                    media = m.get(t) if t in ("image", "audio", "document") else None
                    if media:
                        blob = await svc.connectors["whatsapp"].media(media["id"])
                    text = m.get("text", {}).get("body") or (media or {}).get("caption", "")
                    await svc.incoming("whatsapp", m["from"], names.get(m["from"]) or "+" + m["from"], text, m["id"], m.get("timestamp"), blob,
                                       (media or {}).get("filename") or (f"{t}" if media else None), {"image": "image", "audio": "voice"}.get(t, "file") if media else None)
        else:
            plat = "instagram" if d.get("object") == "instagram" else "messenger"
            for m in e.get("messaging", []):
                msg = m.get("message")
                if not msg or msg.get("is_echo"):
                    continue
                a = (msg.get("attachments") or [None])[0]
                ref = a.get("payload", {}).get("url") if a else None
                await svc.incoming(plat, m["sender"]["id"], f"{plat} user {m['sender']['id'][-6:]}", msg.get("text", ""), msg.get("mid"), str(m.get("timestamp", "")),
                                   None, None, a["type"] if a else None, reference=ref)
