# MimicNet

An investigator-supervised AI honeypot. An AI decoy talks to suspicious accounts inside a scope that a person has approved, picks out identifiers, spots contradictions, links accounts across platforms, and produces a report in which every finding points to its original message.

This is a working prototype for the hackathon problem "Agentic AI-Powered Interactive Honeypots for Cybercrime Suspect Identification and Profiling". Use it only with test accounts, consenting participants and authorised websites.

![A contradiction caught in conversation](docs/img/conversation.png)

## Repository Structure

| Directory | Purpose |
|-----------|---------|
| `backend/` | Backend services and agent orchestration |
| `web/` | Investigator dashboard |
| `shops/` | E-commerce demonstration environments |
| `eval/` | System evaluation |
| `tests/` | Automated testing |
| `docs/` | Project documentation |
| `run.py` | Application entry point |
| `.env.example` | Environment configuration template |

## Start it

You need Python 3.11 or newer. The dashboard is already built, so Node is not needed.

```bash
git clone https://github.com/WannaLearnCodingForFun/MimicNet.git
cd MimicNet
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
python run.py
```

Open the **Investigator** link printed in the terminal. It contains your access code. Then choose **Load the synthetic case** and follow the six steps across the top.

### Turn on the AI (required for the real demonstration)

Without a local model, MimicNet runs in rehearsal mode: rules write the replies, and the dashboard says so. Rules alone do **not** meet the brief's requirement for unscripted AI conversation.

```bash
ollama pull qwen3:8b     # needs roughly 8 GB of free memory; set OLLAMA_MODEL in .env to use another model
ollama serve             # skip this if the Ollama app is already running
```

The yellow "Rehearsal mode" label turns into "Local AI running" within a few seconds.

### Optional extras

- Text in screenshots: install Tesseract (`brew install tesseract`, or `apt install tesseract-ocr`).
- Voice note transcripts: `pip install faster-whisper`. The first use downloads a model.

## Connect two real platforms

The brief requires two, working end to end. Do this from the **Platforms** page. Tokens are encrypted on disk and never shown again.

1. **Telegram** (a few minutes): create a bot with @BotFather, paste the token, and ask a teammate to message the bot.
2. **Messenger** (longer): create a Meta app and a test Page, give your tester a role on the app, expose port 8000 through an https tunnel, set `PUBLIC_URL` in `.env`, restart, save the three values, then register `PUBLIC_URL/webhooks/meta` in the Meta dashboard and subscribe to `messages`.

A platform is marked **Verified live** only after a real message arrives and a reply goes out. Permissions and limits for every platform are in [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

A tunnel exposes the sign-in page too, so keep the access codes private and close the tunnel after the demo.

## How it works

```
Telegram  Messenger  Instagram  WhatsApp  X        Store websites (Playwright)
                       \        |        /
                    common connector interface
                               |
LangGraph:  supervisor > extraction > claim check > correlation > behaviour > conversation > safety gate
                               |                                                                |
                 SQLite (append-only messages, hash-chained log)            send, or hold for the investigator
                               |
             React dashboard: conversations, connections, evidence, platforms
```

| Folder | Contents |
|---|---|
| `backend/mimicnet/agents.py` | The LangGraph pipeline, including the pause for human decisions |
| `backend/mimicnet/policy.py` | The safety gate. Plain code, no model |
| `backend/mimicnet/connectors/` | One file per platform family, all with the same interface |
| `backend/mimicnet/connectors/web.py` | The browser agent. No store-specific scripts |
| `shops/` | Two fictional test stores. Add `/seller` to answer as the seller; use "Change layout" to test adaptation |
| `web/` | Dashboard source. `npm install && npm run build` writes to `backend/static` |
| `eval/` | Extraction check: `python eval/run.py` |
| `tests/` | `python -m pytest` |

## Status against the brief

See [docs/COMPLIANCE.md](docs/COMPLIANCE.md) for each requirement, where it is implemented, and what is still open. Sample outputs are in [docs/sample](docs/sample).
