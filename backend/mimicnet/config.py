import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()

DATA = Path(os.environ.get("DATA_DIR", "data"))
if not DATA.is_absolute():
    DATA = ROOT / DATA
VAULT = DATA / "vault"      # original attachments and page captures
EXPORTS = DATA / "exports"
STATIC = ROOT / "backend" / "static"

PORT = int(os.environ.get("PORT", "8000"))
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
ALLOW_EXTERNAL_AI = os.environ.get("ALLOW_EXTERNAL_AI", "0") == "1"
AUTHORIZED_SITES = [s.strip().rstrip("/") for s in os.environ.get(
    "AUTHORIZED_SITES", "http://127.0.0.1:8101,http://127.0.0.1:8102").split(",") if s.strip()]
REPLY_DELAY = float(os.environ.get("REPLY_DELAY", "1.2"))
