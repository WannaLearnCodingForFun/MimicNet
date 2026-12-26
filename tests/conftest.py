import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]


def wait(fn, t=20):
    end = time.time() + t
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except httpx.HTTPError:
            pass
        time.sleep(.15)
    raise AssertionError("timed out waiting")


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base, data, env):
        self.base, self.data, self.env, self.p = base, data, env, None
        self.c = httpx.Client(base_url=base, timeout=20)

    def start(self):
        self.p = subprocess.Popen([sys.executable, "run.py"] + self.env.pop("_args", []), cwd=ROOT, env={**os.environ, **self.env}, stdout=subprocess.DEVNULL)
        wait(lambda: self.c.get("/api/state").status_code == 401, 40)
        self.login("investigator")

    def codes(self):
        return dict(l.split() for l in (self.data / "access_codes.txt").read_text().splitlines())

    def login(self, role):
        assert self.c.post("/api/login", json={"code": self.codes()[role]}).status_code == 200

    def post(self, path, /, ok=True, **body):
        r = self.c.post("/api" + path, json=body)
        assert (r.status_code == 200) == ok, r.text
        return r.json()

    def get(self, url):
        r = self.c.get("/api" + url)
        assert r.status_code == 200, r.text
        return r.json()

    def conv(self, case, cid):
        return next(c for c in self.get(f"/cases/{case}")["conversations"] if c["id"] == cid)

    def say(self, case, cid, text, reply=True):
        before = len(self.conv(case, cid)["messages"])
        assert self.c.post(f"/api/conversations/{cid}/simulate", data={"text": text}).status_code == 200
        if reply:
            wait(lambda: len(self.conv(case, cid)["messages"]) >= before + 2)
        else:
            wait(lambda: len(self.conv(case, cid)["messages"]) >= before + 1)
            time.sleep(1)
        return self.conv(case, cid)


def approve(api, cid, **k):
    body = dict(objective="Find out who runs this and how it is paid.", goals=["offer", "name", "company", "location", "payment", "website", "phone"], max_turns=20)
    api.post(f"/conversations/{cid}/approve", **{**body, **k})


@pytest.fixture(scope="module")
def make_api(tmp_path_factory):
    running = []

    def go(**env):
        d, p = tmp_path_factory.mktemp("data"), port()
        a = Api(f"http://127.0.0.1:{p}", d, {"DATA_DIR": str(d), "PORT": str(p), "REPLY_DELAY": "0.05", "OLLAMA_URL": "http://127.0.0.1:9", **env})
        a.start()
        running.append(a)
        return a
    yield go
    for a in running:
        a.p.terminate()
        a.p.wait(10)


@pytest.fixture(scope="module")
def fakes():
    p = port()
    pr = subprocess.Popen([sys.executable, "-m", "uvicorn", "tests.fakes:app", "--port", str(p), "--log-level", "warning"], cwd=ROOT)
    c = httpx.Client(base_url=f"http://127.0.0.1:{p}", timeout=20)
    wait(lambda: c.get("/seen").status_code == 200)
    yield c
    pr.terminate()
    pr.wait(10)
