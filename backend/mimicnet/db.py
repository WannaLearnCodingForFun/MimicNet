"""SQLite store. Original messages, page captures and the audit log are append-only:
database triggers refuse UPDATE and DELETE, so AI output can never overwrite them."""
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, ref TEXT UNIQUE NOT NULL, title TEXT NOT NULL, category TEXT,
  background TEXT, previous_refs TEXT, leads TEXT, synthetic INTEGER DEFAULT 0, created_at TEXT, created_by TEXT);
CREATE TABLE IF NOT EXISTS conversations(
  id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id), platform TEXT NOT NULL, mode TEXT NOT NULL,
  account TEXT, peer_id TEXT, peer_name TEXT, url TEXT, status TEXT NOT NULL, status_reason TEXT,
  objective TEXT, goals TEXT DEFAULT '[]', max_turns INTEGER DEFAULT 20, allow_honeytokens INTEGER DEFAULT 0,
  allow_outbound INTEGER DEFAULT 0, opening TEXT, stage TEXT DEFAULT 'none', language TEXT DEFAULT 'en',
  scenario TEXT, approved_by TEXT, approved_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, conv_id INTEGER NOT NULL REFERENCES conversations(id), direction TEXT NOT NULL,
  author TEXT NOT NULL, text TEXT NOT NULL, platform_msg_id TEXT, platform_ts TEXT, ts TEXT NOT NULL,
  attachment TEXT, sha256 TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS msg_dedupe ON messages(conv_id,direction,platform_msg_id) WHERE platform_msg_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS delivery(id INTEGER PRIMARY KEY, msg_id INTEGER, status TEXT, detail TEXT, platform_msg_id TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS derived(id INTEGER PRIMARY KEY, msg_id INTEGER, kind TEXT, text TEXT, engine TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS indicators(
  id INTEGER PRIMARY KEY, conv_id INTEGER, msg_id INTEGER, type TEXT, value TEXT, normalized TEXT,
  start INTEGER, end INTEGER, klass TEXT, source TEXT, status TEXT DEFAULT 'pending', corrected TEXT, remarks TEXT, ts TEXT,
  UNIQUE(msg_id,type,normalized));
CREATE TABLE IF NOT EXISTS contradictions(
  id INTEGER PRIMARY KEY, conv_id INTEGER, field TEXT, value_a TEXT, msg_a INTEGER, value_b TEXT, msg_b INTEGER,
  status TEXT DEFAULT 'pending', probed INTEGER DEFAULT 0, ts TEXT, UNIQUE(conv_id,field,value_a,value_b));
CREATE TABLE IF NOT EXISTS patterns(
  id INTEGER PRIMARY KEY, conv_id INTEGER, msg_id INTEGER, category TEXT, stage TEXT, rule TEXT, phrase TEXT,
  UNIQUE(msg_id,rule));
CREATE TABLE IF NOT EXISTS asks(id INTEGER PRIMARY KEY, conv_id INTEGER, msg_id INTEGER, goal TEXT, outcome TEXT DEFAULT 'open');
CREATE TABLE IF NOT EXISTS relations(
  id INTEGER PRIMARY KEY, conv_a INTEGER, conv_b INTEGER, intel_id INTEGER, kind TEXT, basis_type TEXT, basis TEXT,
  msg_a INTEGER, msg_b INTEGER, score INTEGER, status TEXT DEFAULT 'pending', remarks TEXT, ts TEXT,
  UNIQUE(conv_a,conv_b,intel_id,kind,basis_type,basis));
CREATE TABLE IF NOT EXISTS intel(id INTEGER PRIMARY KEY, ref TEXT, type TEXT, value TEXT, normalized TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY, conv_id INTEGER, kind TEXT, reason TEXT, payload TEXT, thread_id TEXT,
  status TEXT DEFAULT 'pending', decided_by TEXT, decided_at TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, conv_id INTEGER, msg_id INTEGER, level TEXT, text TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS agent_runs(id INTEGER PRIMARY KEY, conv_id INTEGER, msg_id INTEGER, agent TEXT, summary TEXT, detail TEXT, engine TEXT, ms INTEGER, ts TEXT);
CREATE TABLE IF NOT EXISTS honeytokens(
  id INTEGER PRIMARY KEY, conv_id INTEGER, kind TEXT, value TEXT, slug TEXT UNIQUE, state TEXT DEFAULT 'active', ts TEXT, retired_at TEXT);
CREATE TABLE IF NOT EXISTS honeyhits(id INTEGER PRIMARY KEY, token_id INTEGER, conv_id INTEGER, detail TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS captures(
  id INTEGER PRIMARY KEY, conv_id INTEGER, url TEXT, title TEXT, action TEXT, element TEXT, reasoning TEXT,
  file TEXT, annotated TEXT, sha256 TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS remarks(id INTEGER PRIMARY KEY, case_id INTEGER, text TEXT, actor TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS exports(id INTEGER PRIMARY KEY, case_id INTEGER, kind TEXT, file TEXT, sha256 TEXT, actor TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS platform_state(platform TEXT PRIMARY KEY, received INTEGER DEFAULT 0, sent INTEGER DEFAULT 0, last_error TEXT);
CREATE TABLE IF NOT EXISTS secrets(name TEXT PRIMARY KEY, blob BLOB);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts TEXT, actor TEXT, action TEXT, target TEXT, detail TEXT, prev TEXT, hash TEXT);
"""
APPEND_ONLY = ("messages", "captures", "audit", "delivery")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


class DB:
    def __init__(self, path=None):
        for d in (config.DATA, config.VAULT, config.EXPORTS):
            d.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.c = sqlite3.connect(path or config.DATA / "mimicnet.db", check_same_thread=False, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.executescript(SCHEMA)
        for t in APPEND_ONLY:
            for op in ("UPDATE", "DELETE"):
                self.c.execute(f"CREATE TRIGGER IF NOT EXISTS {t}_no_{op} BEFORE {op} ON {t} "
                               f"BEGIN SELECT RAISE(ABORT,'{t} is append-only'); END")

    def all(self, q, *a):
        with self.lock:
            return [dict(r) for r in self.c.execute(q, a).fetchall()]

    def one(self, q, *a):
        with self.lock:
            r = self.c.execute(q, a).fetchone()
            return dict(r) if r else None

    def run(self, q, *a):
        with self.lock:
            return self.c.execute(q, a)

    def insert(self, table, ignore=False, **kw):
        """Returns the new row id, or None when a duplicate was ignored."""
        kw = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in kw.items()}
        q = f"INSERT {'OR IGNORE ' if ignore else ''}INTO {table}({','.join(kw)}) VALUES({','.join('?' * len(kw))})"
        with self.lock:
            cur = self.c.execute(q, tuple(kw.values()))
            return cur.lastrowid if cur.rowcount else None

    # --- original messages -------------------------------------------------
    @staticmethod
    def message_hash(m):
        att = m["attachment"] or ""
        return sha("\x1f".join(str(m[k] or "") for k in
                   ("conv_id", "direction", "author", "text", "platform_msg_id", "platform_ts", "ts")) + "\x1f" + att)

    def add_message(self, **m):
        base = dict(platform_msg_id=None, platform_ts=None, attachment=None)
        base.update(m)
        base["ts"] = now()
        if isinstance(base["attachment"], dict):
            base["attachment"] = json.dumps(base["attachment"], ensure_ascii=False)
        base["sha256"] = self.message_hash(base)
        return self.insert("messages", ignore=True, **base)

    # --- hash-chained audit log --------------------------------------------
    def audit(self, actor, action, target="", detail=None):
        with self.lock:
            last = self.one("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
            prev = last["hash"] if last else "0" * 64
            ts, d = now(), json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
            self.insert("audit", ts=ts, actor=actor, action=action, target=str(target), detail=d, prev=prev,
                        hash=sha("\x1f".join([prev, ts, actor, action, str(target), d])))

    def verify(self):
        prev, bad = "0" * 64, []
        for r in self.all("SELECT * FROM audit ORDER BY id"):
            h = sha("\x1f".join([prev, r["ts"], r["actor"], r["action"], r["target"], r["detail"]]))
            if r["prev"] != prev or h != r["hash"]:
                bad.append(f"audit entry {r['id']}")
            prev = r["hash"]
        msgs = self.all("SELECT * FROM messages")
        bad += [f"message {m['id']}" for m in msgs if self.message_hash(m) != m["sha256"]]
        files = 0
        for m in msgs:
            if m["attachment"]:
                a = json.loads(m["attachment"])
                if a.get("file"):
                    files += 1
                    bad += self._file(config.VAULT / a["file"], a["sha256"])
        for c in self.all("SELECT file,sha256 FROM captures WHERE file IS NOT NULL"):
            files += 1
            bad += self._file(config.VAULT / c["file"], c["sha256"])
        for e in self.all("SELECT file,sha256 FROM exports"):
            files += 1
            bad += self._file(config.EXPORTS / e["file"], e["sha256"])
        n = self.one("SELECT COUNT(*) n FROM audit")["n"]
        return {"ok": not bad, "problems": bad, "messages": len(msgs), "audit_entries": n, "files": files}

    @staticmethod
    def _file(p, digest):
        if not p.exists():
            return [f"missing file {p.name}"]
        return [] if sha(p.read_bytes()) == digest else [f"altered file {p.name}"]
