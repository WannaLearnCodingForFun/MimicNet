"""Access codes, sessions and encrypted storage for platform credentials."""
import os
import secrets as pysecrets

from cryptography.fernet import Fernet

from . import config


def _private_write(path, data: bytes):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


class Security:
    ENV = {"telegram_token": "TELEGRAM_TOKEN", "messenger_token": "MESSENGER_TOKEN", "instagram_token": "INSTAGRAM_TOKEN",
           "whatsapp_token": "WHATSAPP_TOKEN", "whatsapp_phone_id": "WHATSAPP_PHONE_ID", "x_token": "X_TOKEN",
           "meta_app_secret": "META_APP_SECRET", "meta_verify_token": "META_VERIFY_TOKEN"}

    def __init__(self, db):
        self.db = db
        kf = config.DATA / "secret.key"
        if not kf.exists():
            _private_write(kf, Fernet.generate_key())
        self.f = Fernet(kf.read_bytes())
        self.sessions = {}
        cf = config.DATA / "access_codes.txt"
        if not cf.exists():
            _private_write(cf, f"investigator {pysecrets.token_urlsafe(12)}\nviewer {pysecrets.token_urlsafe(12)}\n".encode())
        self.codes = dict(reversed(l.split()) for l in cf.read_text().splitlines() if l.strip())

    def code_for(self, role):
        return next(c for c, r in self.codes.items() if r == role)

    def login(self, code):
        for c, role in self.codes.items():
            if pysecrets.compare_digest(c.encode(), code.encode()):
                sid = pysecrets.token_urlsafe(32)
                self.sessions[sid] = role
                return sid, role
        return None, None

    def put(self, name, value):
        self.db.run("INSERT OR REPLACE INTO secrets(name,blob) VALUES(?,?)", name, self.f.encrypt(value.encode()))

    def get(self, name):
        r = self.db.one("SELECT blob FROM secrets WHERE name=?", name)
        return self.f.decrypt(r["blob"]).decode() if r else os.environ.get(self.ENV.get(name, ""), "")

    def drop(self, name):
        self.db.run("DELETE FROM secrets WHERE name=?", name)
