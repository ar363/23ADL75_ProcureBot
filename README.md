# ProcureBot: Agentic AI for Autonomous Industrial Procurement

Type what you need in plain English ("Order 200 M8x30 stainless bolts by next Friday, and 4 bearings 6205 ASAP").
A crew of five agents reads the request, searches two supplier websites in a real browser, picks the best offer,
places the order through each supplier's own checkout, verifies it, and reports back. You watch it happen in a
live VM-style browser window with a visible cursor.

Everything runs offline on a laptop: the LLM is Gemma 4 E2B served locally by Ollama.

Course: Skill Enhancement Lab – Generative AI (23ADL75), Semester VII, 2026–27.

## Agents

| Agent | What it does |
|---|---|
| Interpreter | Turns the request into JSON line items (part, quantity, need-by date, max price, priority). Asks a question if the request is vague ("order some motors"). |
| Sourcing | Searches every supplier site in the browser, keeps only results that actually match the part, prices them with quantity tiers, and picks a supplier with a single-token decision (~50 ms). |
| Buyer | Checks policy (orders above Rs. 50,000 need manager approval), then adds to cart and checks out with a PO number, need-by date and note. |
| Checker | Opens the supplier's "My Orders" page and verifies SKU, quantity and total. |
| Reporter | Writes a short confirmation from the verified facts. |

## Architecture

```
React UI (web/)  ⇄  FastAPI (server.py)  ──Server-Sent Events──▶  live browser frames + agent activity
                          │
                    procure.py  (5-agent workflow, decision scorer, Playwright browser + cursor)
                          │                                   │
             Ollama: gemma4-agent (local LLM)       headless Chromium
                                                              │
                                     suppliers.py: /suppliers/bbi/  and  /suppliers/apex/
```

## Code layout

| Path | Contents |
|---|---|
| `procure.py` | Agent workflow, single-token decision, part matching, vague-request check, visible browser (Playwright + CDP screencast) |
| `suppliers.py` | The two supplier websites (Bolt & Beam Industrial, Apex Components): catalogue, pricing tiers, cart, checkout, order history |
| `server.py` | FastAPI app: `/api/procure/*` endpoints, SSE streaming, run recording and replay; serves the UI and supplier sites |
| `web/src/procure/` | ProcureBot UI: home screen, VM browser window, agent sidebar, approval and question cards |
| `Modelfile.gemma4-agent` | Ollama model definition (16K context, temperature 0) |

## Setup

```bash
# 1. Python backend
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/playwright install chromium

# 2. Local model
ollama pull gemma4:e2b
ollama create gemma4-agent -f Modelfile.gemma4-agent

# 3. Config
cp .env.example .env        # set MODEL=ollama/gemma4-agent

# 4. Frontend + run
./run.sh                    # builds web/ if needed, then serves http://localhost:8000
```

## Using it

- Open http://localhost:8000, type a request (or pick an example) and click **Let ProcureBot handle it**.
- Try `Buy 10 AC servo motors 750W` to see the approval card, and `Order some motors` to see the clarifying question.
- The supplier sites can be opened directly at `/suppliers/bbi/` and `/suppliers/apex/` to show the placed orders.
- `http://localhost:8000/?replay` replays the last successful run with original timing (demo backup).
- `curl -X POST localhost:8000/api/procure/reset` clears demo orders.

## API

| Endpoint | Description |
|---|---|
| `GET /api/procure/run?request=...` | Start a run; streams events (add `&replay=1` to replay) |
| `POST /api/procure/answer` | Answer a pending approval or question |
| `GET /api/procure/suppliers` | Connected suppliers and approval limit |
| `GET /api/procure/orders` | Orders across all suppliers |
| `POST /api/procure/reset` | Clear demo orders and carts |

## Optional

- **Laya** decision model: set `USE_LAYA=1` in `.env` to add Laya request triage (off by default).

## Report

`ProcureBot_Report.docx` / `.pdf` (git-ignored, generated) contain the project report in the department format.
