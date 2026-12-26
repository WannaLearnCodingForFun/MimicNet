# Status against the problem statement

**Done** means built and covered by an automated test or a recorded browser run. **Needs you** means the code is there but the requirement is met only after you act.

## Required demonstration (section E)

| # | Requirement | Status | Notes |
|---|---|---|---|
| 1 | Two real messaging platforms, end to end | **Needs you** | Telegram and Messenger connectors are tested against stand-in servers, not the real services. Add your tokens and test accounts. |
| 1 | Two differently structured e-commerce test sites | Done | A single page with a chat widget, and a multi-page store with a form and ticket thread. Tested in two layouts each. |
| 1 | Connector code and status for the other platforms | Done | Instagram, WhatsApp and X. They have not been exercised against the real services. |
| 2 | AI handles unexpected information without a script | **Needs you** | Start Ollama. The model path is tested with a stand-in model server; reply quality with a real model has not been measured. Rehearsal mode does not count. |
| 3 | Several indicators, each linked to its message | Done | Character positions are stored, so the exact words are highlighted. |
| 4 | Same identifier found on two platforms | Done | Shown on simulated chats and the test stores. |
| 5 | Pause, review, accept or reject a link | Done | |
| 6 | Export conversation, indicators and report | Done | PDF, CSV, XLSX and JSON, each with a SHA-256 file. |

## What participants must build (section B)

| Part | Status | Where |
|---|---|---|
| a. Messaging integration | Built, live check needed | `connectors/` |
| b. E-commerce, adaptive | Done | `connectors/web.py`. Stops at logins and CAPTCHAs. Chat widgets inside iframes are not supported yet. |
| c. Case creation and leads | Done | Case form, engagement approval |
| d. Autonomous conversation | Needs a local model | `llm.py`, `agents.py` |
| e. Multi-agent design | Done | `agents.py` |
| f. Extraction and classification | Done | `extraction.py`: observed, unverified claim, AI inference |
| g. Cross-platform correlation | Done | `correlation.py`: exact matches and similar wording are separate |
| h. Fraud patterns | Done | `patterns.py`: ranked by the number of supporting phrases, no probabilities |
| i. Dashboard | Done | `web/` |
| j. Investigator controls | Done | Approve, limits, pause, take over, end, correct, audit log |
| k. Account profiles | Done | Evidence page and PDF |
| l. Evidence preservation | Done | Append-only tables, hashes, "Check the evidence" |
| m. Reports | Done | `reports.py` |
| n. Extensible connectors | Done | `connectors/base.py`. History retrieval is limited to what each API offers. |

## Known limitations

- Runs on one computer with SQLite. The slides describe PostgreSQL, pgvector, Neo4j, Redis and MinIO; none of them is used here.
- "Similar wording" compares text, not meaning. Reworded pitches can be missed.
- Two roles only (investigator and view only), shared by access code. There are no personal accounts, so the audit log records the role, not the person.
- Platform credentials are encrypted. Case records and attachments are not: use full-disk encryption.
- Hashes and the chained log reveal changes, but someone with full access to the computer could rebuild the whole chain. Keep exported hashes elsewhere.
- Messenger and Instagram attachments are recorded as references and not downloaded.
- The honeytoken email address is a label only and cannot receive mail. Honeytoken links are reachable from outside only when `PUBLIC_URL` is set. Honeytokens are an addition, not a requirement of the brief.
- Name and place rules miss lower-case names and most Hindi text without a model. See `python eval/run.py`.
