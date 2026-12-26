"""Starts MimicNet and its two test stores. Usage: python run.py [--no-shops]"""
import asyncio
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent / "backend"), str(Path(__file__).parent)]
import uvicorn  # noqa: E402

from mimicnet import config  # noqa: E402
from mimicnet.app import app  # noqa: E402
from shops.app import bazaar, loom  # noqa: E402


async def main():
    # Bind all servers to localhost to prevent unintended external access
    serve = lambda a, p: uvicorn.Server(uvicorn.Config(a, host="127.0.0.1", port=p, log_level="warning"))
    apps = [serve(app, config.PORT)] + ([] if "--no-shops" in sys.argv else [serve(bazaar, 8101), serve(loom, 8102)])

    async def hello():
        while not apps[0].started:
            await asyncio.sleep(.1)
        sec = app.state.svc.sec
        print(f"\nMimicNet is ready.\n\n  Investigator  http://127.0.0.1:{config.PORT}/#code={sec.code_for('investigator')}"
              f"\n  View only     http://127.0.0.1:{config.PORT}/#code={sec.code_for('viewer')}"
              f"\n  Test stores   http://127.0.0.1:8101  http://127.0.0.1:8102  (add /seller to answer as the seller)\n\nPress Ctrl+C to stop.\n", flush=True)
    await asyncio.gather(hello(), *(s.serve() for s in apps))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
