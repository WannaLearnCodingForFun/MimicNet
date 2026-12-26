"""Attachments: hash first, store untouched, then derive text separately."""
import asyncio
import io
import shutil
import uuid

from . import config
from .db import now, sha

MAX = 20_000_000
_whisper = None


def store(blob, name, kind):
    ext = "".join(c for c in (name.rsplit(".", 1)[-1] if "." in (name or "") else "bin").lower() if c.isalnum())[:5] or "bin"
    f = f"att-{uuid.uuid4().hex}.{ext}"
    (config.VAULT / f).write_bytes(blob)
    return dict(kind=kind or "file", name=(name or "file")[:120], file=f, sha256=sha(blob), size=len(blob))


def _image(blob):
    from PIL import Image, ImageOps
    out = []
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(blob))).convert("RGB")
    im.thumbnail((2400, 2400))
    try:
        import cv2
        import numpy as np
        qr = cv2.QRCodeDetector().detectAndDecode(np.array(im)[:, :, ::-1].copy())[0]
        if qr:
            if qr.lower().startswith("upi://"):
                from urllib.parse import parse_qs, urlparse
                q = parse_qs(urlparse(qr).query)
                qr = f"UPI QR code, payee {q.get('pa', ['?'])[0]} name {q.get('pn', ['?'])[0]} amount {q.get('am', ['not set'])[0]}"
            out.append(("qr", qr, "OpenCV"))
    except Exception as e:
        out.append(("note", "", f"QR reading failed: {type(e).__name__}"))
    if shutil.which("tesseract"):
        import pytesseract
        out.append(("ocr", pytesseract.image_to_string(im).strip(), "Tesseract"))
    else:
        out.append(("note", "", "Text reading is off: install Tesseract"))
    return out


def _voice(blob):
    global _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return [("note", "", "Transcription is off: pip install faster-whisper")]
    _whisper = _whisper or WhisperModel("small", device="cpu", compute_type="int8")
    return [("transcript", " ".join(s.text.strip() for s in _whisper.transcribe(io.BytesIO(blob))[0]), "faster-whisper small")]


async def derive(db, msg_id, att):
    fn = {"image": _image, "voice": _voice}.get(att["kind"])
    if not fn:
        return
    try:
        rows = await asyncio.to_thread(fn, (config.VAULT / att["file"]).read_bytes())
    except Exception as e:
        rows = [("note", "", f"This file could not be read ({type(e).__name__})")]
    for kind, text, engine in rows:
        db.insert("derived", msg_id=msg_id, kind=kind, text=text[:8000], engine=engine, ts=now())
