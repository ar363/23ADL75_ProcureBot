"""ProcureBot backend: supplier websites, agent run API and live Server-Sent Events stream."""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import traceback
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

import procure  # noqa: E402  (env must be loaded first)
import suppliers  # noqa: E402

ROOT = Path(__file__).parent
RUNS = ROOT / "runs"
RUNS.mkdir(exist_ok=True)
MODEL = os.getenv("MODEL", "ollama/gemma4-agent")

app = FastAPI(title="ProcureBot")
app.include_router(suppliers.router)
PROCURE_LOCK = threading.Lock()


# ───────────────────────── ProcureBot ─────────────────────────
@app.get("/api/procure/suppliers")
def procure_suppliers():
    return {"suppliers": procure.connected_suppliers(), "approval_limit": procure.APPROVAL_LIMIT, "model": MODEL}


@app.get("/api/procure/orders")
def procure_orders():
    return procure.all_orders()


@app.post("/api/procure/answer")
def procure_answer(body: dict):
    if not procure.answer(str(body.get("id")), str(body.get("answer", ""))):
        raise HTTPException(404, "No pending question")
    return {"ok": True}


@app.post("/api/procure/reset")
def procure_reset():
    for sid in suppliers.SUPPLIERS:
        p = suppliers._orders_path(sid)
        if p.exists():
            p.unlink()
        suppliers.CARTS[sid] = {}
    return {"ok": True}


@app.get("/api/procure/run")
def procure_run(request: str, replay: bool = False, speed: float = 1.0):
    rec_path = RUNS / "procure_last.jsonl"
    if replay:
        if not rec_path.exists():
            raise HTTPException(404, "No recorded ProcureBot run yet")
        events = [json.loads(l) for l in rec_path.read_text().splitlines() if l.strip()]

        def replay_stream():
            prev = 0.0
            for ev in events:
                time.sleep(max(0.0, (ev.get("t", prev) - prev) / speed))
                prev = ev.get("t", prev)
                yield f"data: {json.dumps(ev)}\n\n"
            yield 'data: {"type": "run_end"}\n\n'

        return StreamingResponse(replay_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    if not PROCURE_LOCK.acquire(blocking=False):
        raise HTTPException(409, "ProcureBot is already running a task")
    q: queue.Queue = queue.Queue()
    started = time.time()
    recorded: list[str] = []

    def emit(ev: dict):
        ev["t"] = round(time.time() - started, 2)
        line = json.dumps(ev, default=str)
        recorded.append(line)
        q.put(line)

    def worker():
        try:
            procure.run_procurement(request, emit, MODEL)
            rec_path.write_text("\n".join(recorded))
        except Exception as e:
            traceback.print_exc()
            emit({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            PROCURE_LOCK.release()
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def stream():
        while True:
            try:
                line = q.get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if line is None:
                break
            yield f"data: {line}\n\n"
        yield 'data: {"type": "run_end"}\n\n'

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


DIST = ROOT / "web" / "dist"  # built React UI (npm run build in web/)


@app.get("/")
def index():
    if not (DIST / "index.html").exists():
        raise HTTPException(503, "UI not built: run `cd web && npm install && npm run build`")
    return FileResponse(DIST / "index.html")


if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
