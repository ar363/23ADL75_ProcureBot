"""ProcureBot: an agentic buyer that turns a plain-English request into purchase orders on supplier websites.

Five agents run as a workflow:
  Interpreter  (LLM)      request -> structured line items (part, qty, deadline, budget, priority); may ask a question
  Sourcing     (browser)  searches every connected supplier site, reads the offers; (LLM) picks the best with a reason
  Buyer        (browser)  checks company policy (approval above a limit), then orders through the supplier's checkout
  Checker      (browser)  opens the supplier's "My orders" page and verifies the order matches the request
  Reporter     (LLM)      short summary for the user

The browser is a real headless Chromium driven by Playwright. A visible cursor is injected into every page and
moves, clicks and types like a person; the screen is streamed to the UI as JPEG frames (CDP screencast).
"""
from __future__ import annotations

import base64
import glob
import json
import os
import re
import threading
import time
import urllib.request
from datetime import date, timedelta
from typing import Callable

import suppliers as S

APPROVAL_LIMIT = float(os.getenv("APPROVAL_LIMIT", "50000"))
BASE_URL = os.getenv("PROCURE_BASE_URL", "http://127.0.0.1:8000")
AGENT_KEYS = ["interpreter", "sourcing", "buyer", "checker", "reporter"]

# ───────────────────────── human-in-the-loop questions ─────────────────────────
PENDING: dict[str, dict] = {}


def answer(qid: str, value: str) -> bool:
    p = PENDING.get(qid)
    if not p:
        return False
    p["answer"] = value
    p["event"].set()
    return True


# ───────────────────────── the visible browser ─────────────────────────
CURSOR_JS = r"""
(() => {
  if (window.__pbCursor) return;
  window.__pbCursor = true;
  const pos = JSON.parse(sessionStorage.getItem('__pbPos') || '{"x":640,"y":360}');
  const add = () => {
    const c = document.createElement('div');
    c.id = '__pb_cursor';
    c.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2l16 9.5-7.2 1.6L9.6 20z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>' +
      '<span style="position:absolute;left:22px;top:20px;background:#6d28d9;color:#fff;font:600 11px system-ui;padding:2px 7px;border-radius:9px;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,.25)">ProcureBot</span>';
    Object.assign(c.style, {position:'fixed', left:'0', top:'0', zIndex: 2147483647, pointerEvents:'none',
      transform:`translate(${pos.x}px,${pos.y}px)`, transition:'transform .6s cubic-bezier(.4,.1,.2,1)'});
    document.documentElement.appendChild(c);
    const hl = document.createElement('div');
    hl.id = '__pb_hl';
    Object.assign(hl.style, {position:'fixed', zIndex: 2147483646, pointerEvents:'none', border:'2px solid #7c3aed',
      borderRadius:'6px', boxShadow:'0 0 0 4px rgba(124,58,237,.18)', opacity:'0', transition:'all .35s ease'});
    document.documentElement.appendChild(hl);
  };
  if (document.documentElement) add(); else document.addEventListener('DOMContentLoaded', add);
  window.__pbMove = (x, y) => {
    const c = document.getElementById('__pb_cursor'); if (!c) return;
    c.style.transform = `translate(${x}px,${y}px)`;
    sessionStorage.setItem('__pbPos', JSON.stringify({x, y}));
  };
  window.__pbHighlight = (r) => {
    const h = document.getElementById('__pb_hl'); if (!h) return;
    if (!r) { h.style.opacity = '0'; return; }
    Object.assign(h.style, {left:(r.x-4)+'px', top:(r.y-4)+'px', width:(r.width+8)+'px', height:(r.height+8)+'px', opacity:'1'});
  };
  window.__pbRipple = (x, y) => {
    const r = document.createElement('div');
    Object.assign(r.style, {position:'fixed', left:(x-18)+'px', top:(y-18)+'px', width:'36px', height:'36px', borderRadius:'50%',
      background:'rgba(124,58,237,.35)', zIndex: 2147483646, pointerEvents:'none', transition:'all .45s ease-out'});
    document.documentElement.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = 'scale(2.2)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 500);
  };
})();
"""


def _chromium() -> str | None:
    exe = os.getenv("PW_CHROMIUM")
    if exe:
        return exe
    hits = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))
    return hits[-1] if hits else None


class Screen:
    """One headless Chromium with a tab per supplier; streams the active tab and animates a cursor."""

    def __init__(self, emit: Callable[[dict], None]):
        from playwright.sync_api import sync_playwright

        self.emit = emit
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=_chromium())
        self.ctx = self.browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        self.ctx.add_init_script(CURSOR_JS)
        self.pages: dict[str, object] = {}
        self.cdp: dict[str, object] = {}
        self.active: str | None = None
        self.last_frame = 0.0

    def close(self):
        try:
            self.browser.close()
            self.pw.stop()
        except Exception:
            pass

    # -- tabs & streaming --
    def tab(self, sid: str):
        if sid not in self.pages:
            page = self.ctx.new_page()
            cdp = self.ctx.new_cdp_session(page)

            def on_frame(f, sid=sid, cdp=cdp):
                try:
                    cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})
                except Exception:
                    return
                now = time.time()
                if self.active == sid and now - self.last_frame > 0.07:
                    self.last_frame = now
                    self.emit({"type": "frame", "tab": sid, "data": f["data"]})

            cdp.on("Page.screencastFrame", on_frame)
            page.on("framenavigated", lambda fr, sid=sid, page=page: fr == page.main_frame and self.emit(
                {"type": "browser", "tab": sid, "url": fr.url.replace(BASE_URL, "https://" + sid + ".supplier.demo").replace("/suppliers/" + sid, "")}))
            self.pages[sid], self.cdp[sid] = page, cdp
        if self.active != sid:
            if self.active in self.cdp:
                try:
                    self.cdp[self.active].send("Page.stopScreencast")
                except Exception:
                    pass
            self.active = sid
            self.emit({"type": "tab", "tab": sid})
            self.cdp[sid].send("Page.startScreencast", {"format": "jpeg", "quality": 62, "maxWidth": 1280, "maxHeight": 720})
        return self.pages[sid]

    def snapshot(self):
        """Push one frame immediately (screencast only sends frames when something changes)."""
        if self.active:
            data = self.pages[self.active].screenshot(type="jpeg", quality=62)
            self.emit({"type": "frame", "tab": self.active, "data": base64.b64encode(data).decode()})

    # -- human-like actions --
    def goto(self, sid: str, path: str, say: str = ""):
        page = self.tab(sid)
        if say:
            self.emit({"type": "action", "text": say})
        page.goto(f"{BASE_URL}/suppliers/{sid}{path}", wait_until="domcontentloaded")
        page.wait_for_timeout(350)
        self.snapshot()
        return page

    def _point(self, page, loc):
        loc.scroll_into_view_if_needed()
        box = loc.bounding_box()
        x, y = box["x"] + min(box["width"] / 2, 60), box["y"] + box["height"] / 2
        page.evaluate("([r]) => window.__pbHighlight && window.__pbHighlight(r)", [box])
        page.evaluate("([x, y]) => window.__pbMove && window.__pbMove(x, y)", [x, y])
        page.wait_for_timeout(650)
        return x, y

    def click(self, sid: str, selector: str, say: str, nth: int = 0):
        page = self.tab(sid)
        self.emit({"type": "action", "text": say})
        loc = page.locator(selector).nth(nth)
        x, y = self._point(page, loc)
        page.evaluate("([x, y]) => window.__pbRipple && window.__pbRipple(x, y)", [x, y])
        page.wait_for_timeout(180)
        loc.click()
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(450)
        self.snapshot()

    def type(self, sid: str, selector: str, text: str, say: str, clear: bool = True):
        page = self.tab(sid)
        self.emit({"type": "action", "text": say})
        loc = page.locator(selector).first
        x, y = self._point(page, loc)
        page.evaluate("([x, y]) => window.__pbRipple && window.__pbRipple(x, y)", [x, y])
        loc.click()
        if clear:
            loc.press("Control+A")
            loc.press("Backspace")
        loc.press_sequentially(text, delay=55)
        page.wait_for_timeout(250)

    def fill(self, sid: str, selector: str, value: str, say: str):
        page = self.tab(sid)
        self.emit({"type": "action", "text": say})
        loc = page.locator(selector).first
        self._point(page, loc)
        loc.fill(value)
        page.wait_for_timeout(300)

    def point_at(self, sid: str, selector: str, say: str, nth: int = 0):
        page = self.tab(sid)
        self.emit({"type": "action", "text": say})
        self._point(page, page.locator(selector).nth(nth))
        page.wait_for_timeout(300)
        self.snapshot()


# ───────────────────────── LLM ─────────────────────────
def llm_stream(model: str, system: str, user: str, on_token: Callable[[str], None]) -> str:
    """Stream a completion. Local Ollama models are called directly (fast, no 'thinking'); others via CrewAI's LLM."""
    if model.startswith(("ollama/", "ollama_chat/")):
        body = {"model": model.split("/", 1)[1], "stream": True, "think": False,
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
        req = urllib.request.Request(f"{host}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        out = []
        buf, last = [], 0.0
        with urllib.request.urlopen(req, timeout=300) as r:
            for line in r:
                if not line.strip():
                    continue
                msg = json.loads(line)
                tok = msg.get("message", {}).get("content", "")
                if tok:
                    out.append(tok)
                    buf.append(tok)
                    if time.time() - last > 0.05:
                        on_token("".join(buf))
                        buf, last = [], time.time()
                if msg.get("done"):
                    break
        if buf:
            on_token("".join(buf))
        return "".join(out)
    from crewai import LLM

    text = str(LLM(model=model, temperature=0).call([{"role": "system", "content": system}, {"role": "user", "content": user}]))
    for i in range(0, len(text), 24):
        on_token(text[i:i + 24])
    return text


def decide(model: str, system: str, question: str, options: list[str]) -> dict[str, float] | None:
    """Jev-style decision: instead of generating text, score each predefined option by the probability the model
    assigns to its letter (one token, read from logprobs). Returns {option: probability} or None if unsupported."""
    if not model.startswith(("ollama/", "ollama_chat/")):
        return None
    import math

    letters = [chr(65 + i) for i in range(len(options))]
    body = {"model": model.split("/", 1)[1], "stream": False, "think": False, "logprobs": True, "top_logprobs": 10,
            "options": {"temperature": 0, "num_predict": 1},
            "messages": [{"role": "system", "content": system + f" Answer with exactly one letter: {', '.join(letters)}."},
                         {"role": "user", "content": question}]}
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    try:
        req = urllib.request.Request(f"{host}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=120))
        top = r["logprobs"][0]["top_logprobs"]
    except Exception:
        return None
    lp = {L: -50.0 for L in letters}
    for t in top:
        tok = t["token"].strip().upper()
        if tok in lp:
            lp[tok] = max(lp[tok], t["logprob"])
    m = max(lp.values())
    z = sum(math.exp(v - m) for v in lp.values())
    return {opt: math.exp(lp[L] - m) / z for L, opt in zip(letters, options)}


# ───────────────────────── Laya: fast typed decisions (open-source, Jev-style) ─────────────────────────
_LAYA = {"router": None, "error": None}
_LAYA_LOCK = threading.Lock()
TRIAGE_Q = {
    "priority": {"type": "choice", "instructions": "What does the buyer care about most in `request`?",
                 "criteria": {"fastest": "needs it urgently, ASAP, line down, emergency, quick delivery",
                              "cheapest": "lowest price, cheapest, budget, cost saving",
                              "balanced": "no stated preference between price and speed, a normal deadline"}},
    "urgent": {"type": "noul", "instructions": "Does `request` need the parts urgently?"},
}


def laya_router():
    """Load Laya once (CPU, so it doesn't compete with the local LLM for GPU memory)."""
    with _LAYA_LOCK:
        if _LAYA["router"] is None and _LAYA["error"] is None and os.getenv("USE_LAYA", "0") == "1":
            try:
                from laya import Router

                r = Router(default="english", device=os.getenv("LAYA_DEVICE", "cpu"))
                r.predict({"request": "warm up"}, TRIAGE_Q)
                _LAYA["router"] = r
            except Exception as e:  # Laya is optional: fall back to the LLM's own judgement
                _LAYA["error"] = f"{type(e).__name__}: {e}"
        return _LAYA["router"]


def laya_triage(text: str) -> dict | None:
    r = laya_router()
    if r is None:
        return None
    t = time.time()
    a = r.predict({"request": text}, TRIAGE_Q)["answers"]
    return {"priority": a["priority"]["choice"], "priority_probs": a["priority"]["probabilities"],
            "urgent": a["urgent"]["noul"], "ms": round((time.time() - t) * 1000)}


if os.getenv("USE_LAYA", "0") == "1":
    threading.Thread(target=laya_router, daemon=True).start()  # preload in the background at startup


GENERIC = {"motor", "motors", "sensor", "sensors", "bearing", "bearings", "bolt", "bolts", "nut", "nuts", "part",
           "parts", "supplies", "stuff", "material", "materials", "valve", "valves", "sheet", "sheets", "tool", "tools",
           "fastener", "fasteners", "screw", "screws", "something", "some", "things", "items", "equipment"}
NUMBER_WORDS = r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|thousand|a pair|a couple)\b"


def _tokens(text: str) -> set[str]:
    toks = set()
    for t in S._norm(text):
        toks.add(t.rstrip("s") if len(t) > 3 and not t[-2].isdigit() else t)
        m = re.match(r"(\d+)([a-z]+)$", t)  # "750w" also counts as "750"
        if m:
            toks.add(m.group(1))
    return toks


def match_score(wanted: str, offer: dict) -> float:
    """How well a catalog item matches the requested part: share of the request's key tokens it contains.
    Numbers (sizes, model codes) must all match, otherwise the item is a different part."""
    want = {t for t in _tokens(wanted) if t not in {"ac", "dc", "pc", "pcs", "piece", "pieces", "unit", "units"}}
    if not want:
        return 0.0
    have = _tokens(f"{offer['name']} {offer.get('key', '')}")
    nums = {t for t in want if t.isdigit()}
    if nums and not nums <= have:
        return 0.0
    return len(want & have) / len(want)


def vague_question(request: str, items: list[dict]) -> str | None:
    """Deterministic check for requests too vague to buy safely ("order some motors")."""
    for it in items:
        words = [w for w in re.findall(r"[a-z]+", it["part"].lower()) if w not in {"some", "a", "an", "the", "of"}]
        generic = bool(words) and all(w in GENERIC for w in words)
        no_qty = not re.search(r"\d", request) and not re.search(NUMBER_WORDS, request.lower())
        if generic or no_qty:
            kind = words[-1] if words else "part"
            options = sorted({p[1] for p in S.PARTS if kind.rstrip("s") in p[1].lower() or kind.rstrip("s") in p[2].lower()})[:5]
            ask = f"Which {kind.rstrip('s')} do you need" if generic else f"How many {it['part']} do you need"
            hint = (" Options in the connected catalogs: " + "; ".join(options) + ".") if generic and options else ""
            return f"{ask}, and how many?{hint}" if generic else f"{ask}?"
    return None


def _json_from(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


# ───────────────────────── the workflow ─────────────────────────
class Run:
    def __init__(self, request: str, emit: Callable[[dict], None], model: str):
        self.request, self.raw_emit, self.model = request, emit, model
        self.agent = "interpreter"
        self.po_seq = int(time.time()) % 10000

    def emit(self, ev: dict):
        ev.setdefault("agent", self.agent)
        self.raw_emit(ev)

    def start(self, agent: str, title: str = ""):
        self.agent = agent
        self.emit({"type": "agent_start", "title": title})

    def done(self, summary: str = ""):
        self.emit({"type": "agent_done", "text": summary})

    def think(self, system: str, user: str) -> str:
        self.emit({"type": "llm_start"})
        return llm_stream(self.model, system, user, lambda t: self.emit({"type": "token", "text": t}))

    def ask(self, kind: str, text: str, options: list[str] | None = None, details: dict | None = None) -> str:
        qid = f"q{int(time.time() * 1000)}"
        PENDING[qid] = {"event": threading.Event(), "answer": None}
        self.emit({"type": "ask", "id": qid, "kind": kind, "text": text, "options": options or [], "details": details or {}})
        PENDING[qid]["event"].wait(timeout=600)
        ans = PENDING.pop(qid)["answer"] or ""
        self.emit({"type": "answered", "id": qid, "answer": ans})
        return ans

    # 1 ── Interpreter
    def interpret(self, request: str) -> list[dict]:
        today = date.today()
        system = ("You are the Interpreter agent of an industrial procurement assistant. Convert the buyer's request "
                  "into JSON only, no prose. Schema: {\"items\": [{\"part\": short search phrase for the part (size, "
                  "material, standard), \"quantity\": integer, \"need_by\": \"YYYY-MM-DD\" or null, "
                  "\"max_unit_price\": number or null, \"priority\": \"cheapest\"|\"fastest\"|\"balanced\"}], "
                  "\"question\": null or ONE short clarifying question if the part or quantity is genuinely unclear}. "
                  f"Today is {today.isoformat()} ({today.strftime('%A')}). 'ASAP' means priority fastest. "
                  "Supplier catalogs contain fasteners, bearings, motors, sensors, PLCs, power supplies, pneumatics, "
                  "sheet metal, aluminium profiles, belts, welding rods, cutting oil, gloves and drill bits.")
        for _ in range(2):
            text = self.think(system, request)
            data = _json_from(text) or {}
            q = data.get("question")
            items = [i for i in data.get("items") or [] if i.get("part")]
            if "Clarification:" not in request:
                q = vague_question(request, items) or (q if not items else None)
            else:
                q = None
            if q:
                ans = self.ask("question", str(q))
                request = f"{request}\nClarification: {q} -> {ans}"
                continue
            if items:
                for it in items:
                    it["quantity"] = max(1, int(float(it.get("quantity") or 1)))
                    it["priority"] = it.get("priority") or "balanced"
                return items
        m = re.search(r"\d+", request)  # last-resort parse
        return [{"part": request, "quantity": int(m.group(0)) if m else 1, "need_by": None,
                 "max_unit_price": None, "priority": "balanced"}]

    # 2 ── Sourcing
    def source(self, screen: Screen, item: dict) -> dict | None:
        offers = []
        need_by = item.get("need_by")
        days_left = (date.fromisoformat(need_by) - date.today()).days if need_by else None
        for sid, sup in S.SUPPLIERS.items():
            self.emit({"type": "status", "text": f"Searching {sup['name']} for “{item['part']}”"})
            screen.goto(sid, "/", say=f"Opening {sup['name']}")
            screen.type(sid, "[data-testid=search-input]", item["part"], say=f"Typing “{item['part']}” into search")
            screen.click(sid, "[data-testid=search-button]", say="Clicking Search")
            page = screen.pages[sid]
            rows = page.locator("[data-testid=result-row]")
            if rows.count() == 0:
                offers.append({"supplier": sid, "supplier_name": sup["name"], "found": False})
                continue
            cands = [json.loads(rows.nth(i).get_attribute("data-offer")) for i in range(rows.count())]
            scored = sorted(((match_score(item["part"], c), i, c) for i, c in enumerate(cands)), key=lambda x: (-x[0], x[1]))
            score, idx, o = scored[0]
            if score < 0.6:  # nothing here is actually the requested part
                screen.point_at(sid, "[data-testid=result-row]", say=f"No exact match for “{item['part']}” here", nth=idx)
                offers.append({"supplier": sid, "supplier_name": sup["name"], "found": False,
                               "note": f"closest was {o['name']}"})
                continue
            screen.point_at(sid, "[data-testid=result-row]", say=f"Best match: {o['name']}", nth=idx)
            qty = max(item["quantity"], o["moq"])
            it = S.item_by_sku(sid, o["sku"])
            up = S.unit_price(it, qty)
            dd = S.delivery_days(it, qty)
            offers.append({
                "supplier": sid, "supplier_name": sup["name"], "found": True, "sku": o["sku"], "name": o["name"],
                "unit_price": up, "total": round(up * qty, 2), "qty": qty, "stock": o["stock"], "delivery_days": dd,
                "arrives": (date.today() + timedelta(days=dd)).isoformat(),
                "meets_deadline": days_left is None or dd <= days_left,
                "within_budget": not item.get("max_unit_price") or up <= float(item["max_unit_price"]),
                "rating": sup["rating"],
            })
        self.emit({"type": "offers", "item": item, "offers": offers})

        valid = [o for o in offers if o.get("found")]
        if not valid:
            return None
        feasible = [o for o in valid if o["meets_deadline"] and o["within_budget"]]
        pool = feasible or valid
        pri = item.get("priority", "balanced")
        key = {"cheapest": lambda o: o["total"], "fastest": lambda o: (o["delivery_days"], o["total"])}.get(
            pri, lambda o: o["total"] * (1 + 0.03 * o["delivery_days"]))
        best = min(pool, key=key)

        table = "\n".join(
            f"- {o['supplier']} ({o['supplier_name']}): {o['name']}, {S.inr(o['unit_price'])}/unit, total {S.inr(o['total'])}, "
            f"delivery {o['delivery_days']} days (arrives {o['arrives']}), stock {o['stock']}, "
            f"{'meets' if o['meets_deadline'] else 'MISSES'} deadline, {'within' if o['within_budget'] else 'OVER'} budget"
            for o in valid)
        need = (f"Need: {item['quantity']} x {item['part']}; need by {need_by or 'no deadline'}; "
                f"max unit price {item.get('max_unit_price') or 'none'}; priority {pri}.")
        rule = "Never choose an offer that misses the deadline or is over budget when another offer meets both."
        # Jev-style: score the predefined options directly (one token), then explain in one sentence
        lettered = "\n".join(f"{chr(65 + i)}) {o['supplier_name']}: {S.inr(o['unit_price'])}/unit, total {S.inr(o['total'])}, "
                             f"{o['delivery_days']} days, {'meets' if o['meets_deadline'] else 'MISSES'} deadline, "
                             f"{'within' if o['within_budget'] else 'OVER'} budget" for i, o in enumerate(valid))
        self.emit({"type": "status", "text": "Scoring the offers with a single-token decision (Jev-style)"})
        probs = decide(self.model, "You are a procurement decision model choosing the best supplier. " + rule,
                       f"{need}\nOptions:\n{lettered}\nWhich supplier should we buy from?", [o["supplier"] for o in valid])
        if probs:
            choice = max(probs, key=probs.get)
            self.emit({"type": "scores", "probs": probs, "names": {o["supplier"]: o["supplier_name"] for o in valid}})
            text = self.think("You are the Sourcing agent. In ONE short sentence, explain why the chosen supplier is the "
                              "best option, comparing price and delivery. No preamble.",
                              f"{need}\nOffers:\n{table}\nChosen: {choice}")
            text = f"CHOICE: {choice}\nREASON: {text.strip()}"
        else:
            system = ("You are the Sourcing agent. Choose ONE supplier for this line item. Reply in exactly this format:\n"
                      "CHOICE: <supplier id>\nREASON: <one or two short sentences comparing price and delivery>\n" + rule)
            text = self.think(system, f"{need}\nOffers:\n{table}")
        m = re.search(r"CHOICE:\s*([a-z]+)", text, re.I)
        pick = next((o for o in valid if m and o["supplier"] == m.group(1).lower()), None)
        if pick is None or (pick not in feasible and feasible):
            pick = best
            self.emit({"type": "note", "text": f"Policy check: switched to {best['supplier_name']} (meets deadline and budget)."})
        reason = (re.search(r"REASON:\s*(.+)", text, re.S).group(1).strip() if re.search(r"REASON:", text) else "")
        self.emit({"type": "decision", "item": item, "choice": pick, "reason": reason, "probs": probs})
        return pick

    # 3 ── Buyer
    def buy(self, screen: Screen, item: dict, offer: dict) -> dict | None:
        sid = offer["supplier"]
        if offer["total"] > APPROVAL_LIMIT:
            ans = self.ask("approval",
                           f"This order is {S.inr(offer['total'])}, above the {S.inr(APPROVAL_LIMIT)} approval limit. "
                           f"Approve buying {offer['qty']} × {offer['name']} from {offer['supplier_name']}?",
                           ["Approve", "Reject"], details=offer)
            if not ans.lower().startswith("approve"):
                self.emit({"type": "note", "text": "Manager rejected the purchase; skipping this item."})
                return None
            self.emit({"type": "note", "text": "Manager approved; placing the order."})
        self.po_seq += 1
        po = f"PB-{date.today():%y%m%d}-{self.po_seq:04d}"
        page = screen.tab(sid)
        if f"/suppliers/{sid}/search" not in page.url:
            screen.goto(sid, f"/search?q={urllib.request.quote(item['part'])}", say="Returning to search results")
        sel = f"[data-testid=result-row][data-sku='{offer['sku']}'] [data-testid=result-link]"
        screen.click(sid, sel, say=f"Opening {offer['name']}")
        screen.type(sid, "[data-testid=qty-input]", str(offer["qty"]), say=f"Setting quantity to {offer['qty']}")
        screen.click(sid, "[data-testid=add-to-cart]", say="Adding to cart")
        screen.click(sid, "[data-testid=checkout-button]", say="Proceeding to checkout")
        screen.type(sid, "[data-testid=po-ref]", po, say=f"Entering PO number {po}")
        if item.get("need_by"):
            screen.fill(sid, "[data-testid=need-by]", item["need_by"], say=f"Setting required-by date {item['need_by']}")
        screen.type(sid, "[data-testid=note]", "Ordered autonomously by ProcureBot", say="Adding a delivery note")
        screen.click(sid, "[data-testid=place-order]", say="Placing the order")
        oid = screen.pages[sid].locator("[data-testid=order-id]").inner_text().strip()
        screen.point_at(sid, "[data-testid=order-id]", say=f"Order {oid} confirmed")
        order = {"id": oid, "po": po, **offer}
        self.emit({"type": "order", "order": order})
        return order

    # 4 ── Checker
    def check(self, screen: Screen, order: dict) -> bool:
        sid = order["supplier"]
        screen.click(sid, "[data-testid=orders-link]", say="Opening My Orders to verify")
        rows = screen.pages[sid].locator("[data-testid=order-row]")
        for i in range(rows.count()):
            o = json.loads(rows.nth(i).get_attribute("data-order"))
            if o["id"] == order["id"]:
                screen.point_at(sid, "[data-testid=order-row]", say=f"Found {o['id']} in the supplier's order list", nth=i)
                line = next((l for l in o["lines"] if l["sku"] == order["sku"]), None)
                ok = bool(line and line["qty"] == order["qty"] and abs(o["total"] - order["total"]) < 0.5)
                self.emit({"type": "verify", "order": order, "ok": ok,
                           "checks": [f"Order {o['id']} exists on {order['supplier_name']}",
                                      f"Item {order['sku']} · quantity {line['qty'] if line else '?'} (asked {order['qty']})",
                                      f"Total {S.inr(o['total'])} matches the quoted {S.inr(order['total'])}",
                                      f"PO reference {o['po_ref']} · arrives {o['eta']}"]})
                return ok
        self.emit({"type": "verify", "order": order, "ok": False, "checks": ["Order not found in supplier's list"]})
        return False

    # 5 ── Reporter
    def report(self, items: list[dict], orders: list[dict], skipped: list[str]) -> str:
        facts = "\n".join(f"- {o['qty']} x {o['name']} from {o['supplier_name']}, order {o['id']}, PO {o['po']}, "
                          f"{S.inr(o['total'])}, arrives {o['arrives']}" for o in orders) or "- nothing was ordered"
        if skipped:
            facts += "\nNot ordered: " + "; ".join(skipped)
        system = ("You are the Reporter agent. Write a short confirmation for the buyer in Markdown: one sentence "
                  "summary, then one bullet per order (item, supplier, order id, total, arrival date), then one line "
                  "on anything not ordered. Under 90 words. Use only the facts given.")
        return self.think(system, f"Request: {self.request}\nFacts:\n{facts}")

    def run(self):
        self.emit({"type": "run_start", "agents": AGENT_KEYS})
        self.start("interpreter", "Understanding the request")
        items = self.interpret(self.request)
        for it in items:  # Laya triage: priority + urgency in one ~70 ms forward pass per item
            phrase = f"{it['quantity']} x {it['part']}" + (f" by {it['need_by']}" if it.get("need_by") else "")
            tri = laya_triage(f"{self.request}\nFocus on this line: {phrase}")
            if tri:
                if max(tri["priority_probs"].values()) >= 0.6:
                    it["priority"] = tri["priority"]
                it["triage"] = tri
        self.emit({"type": "items", "items": items})
        self.done(f"{len(items)} line item(s)")

        screen = Screen(self.emit)
        orders, skipped = [], []
        try:
            for n, item in enumerate(items, 1):
                label = f"Item {n}/{len(items)}: {item['quantity']} × {item['part']}"
                self.start("sourcing", label)
                pick = self.source(screen, item)
                self.done(f"Chose {pick['supplier_name']}" if pick else "No supplier carries it")
                if not pick:
                    skipped.append(f"{item['part']} (not found at any supplier)")
                    continue
                self.start("buyer", label)
                order = self.buy(screen, item, pick)
                self.done(f"Order {order['id']}" if order else "Not ordered")
                if not order:
                    skipped.append(f"{item['part']} (approval rejected)")
                    continue
                self.start("checker", label)
                ok = self.check(screen, order)
                self.done("Verified ✓" if ok else "Mismatch")
                orders.append(order)
        finally:
            screen.close()
        self.start("reporter", "Summarising")
        summary = self.report(items, orders, skipped)
        self.done()
        self.emit({"type": "final", "summary": summary, "orders": orders, "skipped": skipped})


def run_procurement(request: str, emit: Callable[[dict], None], model: str):
    Run(request, emit, model).run()


def connected_suppliers() -> list[dict]:
    out = []
    for sid, s in S.SUPPLIERS.items():
        cat = S.CATALOG[sid]
        out.append({"id": sid, "name": s["name"], "short": s["short"], "city": s["city"], "tagline": s["tagline"],
                    "color": s["color"], "accent": s["accent"], "rating": s["rating"], "parts": len(cat),
                    "in_stock": sum(1 for i in cat if i["stock"] > 0),
                    "lead": f"{s['lead'][0]}-{s['lead'][1]} days", "url": f"/suppliers/{sid}/",
                    "orders": len(S.load_orders(sid))})
    return out


def all_orders() -> list[dict]:
    rows = []
    for sid, s in S.SUPPLIERS.items():
        for o in S.load_orders(sid):
            rows.append({**o, "supplier_name": s["name"]})
    return sorted(rows, key=lambda o: o["placed"], reverse=True)
