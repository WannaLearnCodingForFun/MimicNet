"""Browser agent for authorised e-commerce sites. It has no per-site scripts: it lists what is visible on the page,
scores each element for the job at hand, and looks again before every action, so a changed layout is handled.
It stops at logins, CAPTCHAs and anything outside the authorised origins."""
import asyncio
import re
import uuid
from urllib.parse import urlparse

from .. import config
from ..db import now, sha
from .base import Connector, SendError

SCAN = """() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0' };
  const lab = e => { const a = e.getAttribute('aria-labelledby');
    return [e.getAttribute('aria-label'), a && document.getElementById(a)?.innerText, e.labels && [...e.labels].map(l => l.innerText).join(' '),
      e.placeholder, e.title, e.matches('input,textarea') ? '' : e.innerText, e.type === 'submit' ? e.value : ''].filter(Boolean).join(' | ').slice(0, 160) };
  document.querySelectorAll('[data-mn]').forEach(e => e.removeAttribute('data-mn'));
  return [...document.querySelectorAll('a,button,input,textarea,select,[role=button],[role=link],[role=textbox],[contenteditable=true]')]
    .filter(e => vis(e) && !e.disabled).slice(0, 250).map((e, i) => { e.setAttribute('data-mn', i);
      const f = e.closest('form');
      return { i, tag: e.tagName.toLowerCase(), type: (e.type || '').toLowerCase(), role: e.getAttribute('role') || '', label: lab(e),
        name: (e.name || '') + ' ' + (e.id || ''), href: e.href || '', required: !!e.required, value: e.value || '',
        form: f ? [...document.forms].indexOf(f) : -1, search: !!e.closest('[role=search]') || e.type === 'search' } }) }"""
# Finds the message list by locating the last thing we sent, then reads its siblings.
THREAD = """sent => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim(), want = norm(sent);
  let el = [...document.querySelectorAll('body *')].filter(e => !e.matches('textarea,input,script,style') && norm(e.innerText).includes(want))
    .sort((a, b) => norm(a.innerText).length - norm(b.innerText).length)[0];
  if (!el) return null;
  while (el.parentElement && el.parentElement !== document.body && el.parentElement.children.length < 2) el = el.parentElement;
  let list = el.parentElement;
  for (let p = el; p && p !== document.body; p = p.parentElement)
    if (p.matches('[role=log],[aria-live],ul,ol')) { list = p; break }
  return [...list.children].map(c => { const parts = [...c.querySelectorAll('*')].filter(x => !x.children.length && norm(x.innerText)).map(x => norm(x.innerText));
    const t = parts.sort((a, b) => b.length - a.length)[0] || norm(c.innerText); return t }).filter(Boolean) }"""
BLOCK = """() => { const t = document.body.innerText.toLowerCase();
  if (document.querySelector('iframe[src*=captcha],.g-recaptcha,.h-captcha,[id*=captcha],[name*=captcha]') || /verify (that )?you are (a )?human|i.m not a robot/.test(t)) return 'a CAPTCHA';
  if (document.querySelector('input[type=password]')) return 'a login'; return '' }"""

WORDS = {
    "open_chat": {r"\bchat\b": 5, r"\bmessage (?:us|seller)\b": 5, r"need help|ask (?:us|the seller|a question)|talk to|support|help ?desk": 4, r"\bhelp\b": 2, r"close|minimi": -9},
    "contact": {r"contact|enquir|inquir|write to us|get in touch|ask a question|reach us": 5, r"seller": 2, r"about": 1, r"privacy|terms|cart|login|sign": -6},
    "product": {r"view|details|see (?:item|product)|buy": 3, r"₹|rs\.? ?\d|\d% off": 4, r"cart|checkout|login|sign|contact|about|policy|home": -6},
    "message": {r"message|enquiry|question|type|write|reply|describe|how can we": 5, r"search|coupon|email|name|phone|newsletter": -6},
    "send": {r"\bsend\b|submit|\bask\b|post reply|➤": 5, r"search|subscribe|cancel|close|newsletter": -6},
}


def score(el, intent):
    s, why = 0, []
    text = f"{el['label']} {el['name']}".lower()
    for rx, w in WORDS[intent].items():
        m = re.search(rx, text)
        if m:
            s += w
            if w > 0:
                why.append(f'"{m.group(0)}"')
    if intent == "message":
        if el["tag"] == "textarea" or el["role"] == "textbox":
            s += 4
            why.append("multi-line text box" if el["tag"] == "textarea" else "text box")
        elif not (el["tag"] == "input" and el["type"] in ("text", "")):
            return -99, why
        if el["search"]:
            s -= 9
    elif intent == "send" and el["type"] == "submit":
        s += 2
        why.append("submit button")
    elif intent in ("open_chat", "send") and el["tag"] in ("input", "textarea", "select"):
        return -99, why
    elif intent in ("contact", "product") and not el["href"]:
        return -99, why
    return s, why


def best(els, intent, need=3):
    ranked = sorted(((*score(e, intent), e) for e in els), key=lambda x: -x[0])
    if ranked and ranked[0][0] >= need:
        s, why, e = ranked[0]
        return e, f"Chosen from {len(els)} visible elements because it matches {' and '.join(why)}."
    return None, ""


class Web(Connector):
    name, label = "ecommerce", "E-commerce websites"
    supports = ("Open approved URLs", "Find product, seller and contact pages", "Find chat widgets and enquiry forms", "Send and receive", "Page captures with hashes")
    limits = "Only the origins in AUTHORIZED_SITES. Stops at logins, CAPTCHAs and other origins."

    def __init__(self, svc):
        super().__init__(svc)
        self.pw = self.browser = None
        self.s = {}

    async def connect(self):
        try:
            from playwright.async_api import async_playwright
            if not self.browser:
                self.pw = await async_playwright().start()
                self.browser = await self.pw.chromium.launch()
            self.state, self.reason, self.account = "Connected", "Browser ready. Authorised: " + ", ".join(config.AUTHORIZED_SITES), "Isolated Chromium"
        except Exception as e:
            self.state, self.reason = "Error", "The browser did not start. Run: playwright install chromium. " + str(e).splitlines()[0][:160]

    async def close(self):
        for c in list(self.s):
            await self.end(c)
        if self.browser:
            await self.browser.close()
            await self.pw.stop()
            self.browser = None

    @staticmethod
    def allowed(url):
        u = urlparse(url)
        return f"{u.scheme}://{u.netloc}" in config.AUTHORIZED_SITES

    async def start(self, conv, opening):
        if not self.allowed(conv["url"]):
            raise SendError("That address is not on the list of authorised sites (AUTHORIZED_SITES).")
        if not self.browser:
            await self.connect()
        if not self.browser:
            raise SendError(self.reason)
        ctx = await self.browser.new_context(viewport={"width": 1180, "height": 760}, accept_downloads=False)

        async def guard(route):
            u = route.request.url
            await (route.continue_() if u.startswith(("data:", "blob:")) or self.allowed(u) else route.abort())
        await ctx.route("**/*", guard)
        page = await ctx.new_page()
        page.set_default_timeout(8000)
        s = self.s[conv["id"]] = dict(ctx=ctx, page=page, sent=[], seen=0, reload=False, task=None, idle=0, lock=asyncio.Lock())
        try:
            async with s["lock"]:
                await page.goto(conv["url"])
                await self._capture(conv["id"], "Opened the approved address")
                await self._blocked(page)
                await self._browse(conv["id"], page)
                mid = await self._deliver(conv, opening)
        except Exception as e:
            await self._capture(conv["id"], "Stopped here", why=str(e).splitlines()[0][:200])
            await self.end(conv["id"])
            raise e if isinstance(e, SendError) else SendError("The page could not be operated: " + str(e).splitlines()[0][:160])
        s["task"] = asyncio.create_task(self._watch(conv["id"]))
        return mid

    async def end(self, cid):
        s = self.s.pop(cid, None)
        if s:
            if s["task"] and s["task"] is not asyncio.current_task():
                s["task"].cancel()
            await s["ctx"].close()

    async def _blocked(self, page):
        b = await page.evaluate(BLOCK)
        if b:
            raise SendError(f"The page asks for {b}. MimicNet does not bypass it, so the engagement stopped.")

    async def _capture(self, cid, action, el=None, why=""):
        page = self.s[cid]["page"]
        try:
            png = await page.screenshot()
            name = f"web-{uuid.uuid4().hex}.png"
            (config.VAULT / name).write_bytes(png)
            note = None
            if el is not None:
                loc = page.locator(f"[data-mn='{el['i']}']")
                old = await loc.evaluate("e => { const o = e.style.cssText; e.style.outline = '4px solid #6b2fb3'; e.style.outlineOffset = '3px'; return o }")
                note = name.replace("web-", "marked-")
                await page.screenshot(path=str(config.VAULT / note))
                await loc.evaluate("(e, o) => { e.style.cssText = o }", old)
            self.svc.db.insert("captures", conv_id=cid, url=page.url, title=await page.title(), action=action, element=(el or {}).get("label", "")[:120],
                               reasoning=why, file=name, annotated=note, sha256=sha(png), ts=now())
            self.svc.notify(cid)
        except Exception:
            pass   # a missing picture must not break the engagement; the action itself is still logged as a message

    async def _follow(self, cid, page, intent, action):
        el, why = best(await page.evaluate(SCAN), intent, 4)
        if not el or not self.allowed(el["href"]):
            return False
        await self._capture(cid, action, el, why)
        await page.locator(f"[data-mn='{el['i']}']").click()
        await page.wait_for_load_state()
        await self._blocked(page)
        return True

    async def _browse(self, cid, page):
        """Read one product page, then go back."""
        home = page.url
        if await self._follow(cid, page, "product", "Found a product to read"):
            if page.url != home:
                await self._capture(cid, "Recorded the product page")
                await page.goto(home)

    async def _composer(self, cid, page):
        for step in range(4):
            await self._blocked(page)
            els = await page.evaluate(SCAN)
            box, why = best(els, "message", 5)
            if box:
                return els, box, why
            if step % 2 == 0:
                el, w = best(els, "open_chat", 4)
                if el:
                    await self._capture(cid, "Opened the chat", el, w)
                    await page.locator(f"[data-mn='{el['i']}']").click()
                    await page.wait_for_timeout(500)
                    continue
            if not await self._follow(cid, page, "contact", "Went to the contact page"):
                break
        raise SendError("No chat box or enquiry form was found on this page.")

    async def _deliver(self, conv, text):
        cid, page = conv["id"], self.s[conv["id"]]["page"]
        s = self.s[cid]
        els, box, why = await self._composer(cid, page)
        if s.get("box") != box["label"]:   # first time, or the layout changed
            await self._capture(cid, "Found where to write", box, why)
            s["box"] = box["label"]
        for e in els:   # other required fields in the same form get decoy details only
            if e["form"] == box["form"] and e["form"] >= 0 and e["i"] != box["i"] and e["tag"] == "input" and e["type"] in ("text", "email", "") and not e["value"]:
                k = f"{e['label']} {e['name']}".lower()
                v = f"meera.case{conv['case_id']}@example.invalid" if e["type"] == "email" or "mail" in k else "Meera" if "name" in k else None
                if v:
                    await page.locator(f"[data-mn='{e['i']}']").fill(v)
                elif e["required"]:
                    raise SendError(f"The form requires \"{e['label'] or e['name']}\", which is outside the approved details.")
        await page.locator(f"[data-mn='{box['i']}']").fill(text)
        same = [e for e in els if e["form"] == box["form"]] if box["form"] >= 0 else els
        btn, w = best(same, "send", 2)
        before = page.url
        nav = []
        page.once("framenavigated", lambda f: nav.append(1))
        if btn:
            await self._capture(cid, "Sent the message", btn, w)
            await page.locator(f"[data-mn='{btn['i']}']").click()
        else:
            await page.locator(f"[data-mn='{box['i']}']").press("Enter")
        await page.wait_for_timeout(700)
        await page.wait_for_load_state()
        s["reload"] = bool(nav) or page.url != before
        s["sent"].append(re.sub(r"\s+", " ", text).strip())
        t = await page.evaluate(THREAD, s["sent"][-1])
        if t is None:
            raise SendError("The message did not appear on the page after sending, so delivery is not confirmed.")
        s["seen"] = max(s["seen"], len([x for x in t[:self._last(t, s)] if not self._ours(x, s)])) if len(s["sent"]) > 1 else len([x for x in t[:self._last(t, s)] if not self._ours(x, s)])
        return f"web-{cid}-{len(s['sent'])}"

    @staticmethod
    def _ours(x, s):
        return any(x == m or m in x for m in s["sent"])

    def _last(self, t, s):
        return max((i for i, x in enumerate(t) if s["sent"][-1] in x), default=len(t))

    async def send(self, conv, text):
        if conv["id"] not in self.s:
            raise SendError("The browser session has ended. Approve a new engagement to continue.")
        async with self.s[conv["id"]]["lock"]:
            try:
                return await self._deliver(conv, text)
            except SendError:
                raise
            except Exception as e:
                raise SendError("The page could not be operated: " + str(e).splitlines()[0][:160]) from None

    async def _watch(self, cid):
        while cid in self.s:
            await asyncio.sleep(1.5)
            s = self.s.get(cid)
            if not s:
                return
            fresh = []
            try:
                async with s["lock"]:
                    s["idle"] += 1
                    if s["reload"] and s["idle"] % 2 == 0:
                        await s["page"].reload()
                    t = await s["page"].evaluate(THREAD, s["sent"][-1])
                    inc = [x for x in t or [] if not self._ours(x, s)]
                    if len(inc) > s["seen"]:
                        fresh, s["seen"] = [(n, x) for n, x in enumerate(inc)][s["seen"]:], len(inc)
                        await self._capture(cid, "Received a reply")
            except Exception as e:
                self.svc.fail(cid, "The shop page stopped responding: " + str(e).splitlines()[0][:120])
                await self.end(cid)
                return
            for n, x in fresh:
                await self.svc.incoming_for(cid, x, f"in-{n}")
