"""Two fictional industrial-parts supplier websites (server-rendered), used by ProcureBot's browser agent.

  /suppliers/bbi   Bolt & Beam Industrial: classic, dense B2B catalog (blue/orange)
  /suppliers/apex  Apex Components: modern card-based storefront (green/dark)

Both sell an overlapping catalog with different prices, quantity breaks, stock and lead times, so the
agent has a real choice to make. Orders are stored per supplier in data/suppliers/orders_<id>.json.
Every interactive element carries a data-testid so the agent's browser actions are stable.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import DictLoader, Environment, select_autoescape

ROOT = Path(__file__).parent
STORE = ROOT / "data" / "suppliers"
STORE.mkdir(parents=True, exist_ok=True)
CUSTOMER = "ProcureBot Manufacturing Pvt Ltd"

# ───────────────────────── catalog ─────────────────────────
# (key, name, category, spec, base price ₹, unit)
PARTS = [
    ("bolt-m8x30-ss", "Hex Bolt M8 x 30 mm, Stainless Steel A2-70", "Fasteners", "DIN 933 · A2-70 · full thread", 9.5, "pc"),
    ("bolt-m6x20-zn", "Hex Bolt M6 x 20 mm, Zinc Plated 8.8", "Fasteners", "DIN 933 · grade 8.8 · zinc", 3.2, "pc"),
    ("bolt-m10x50-ss", "Hex Bolt M10 x 50 mm, Stainless Steel A2-70", "Fasteners", "DIN 931 · A2-70 · part thread", 21.0, "pc"),
    ("nut-m8-nylock", "Nylock Nut M8, Stainless Steel", "Fasteners", "DIN 985 · A2", 3.8, "pc"),
    ("washer-m8-flat", "Flat Washer M8, Stainless Steel", "Fasteners", "DIN 125 · A2", 1.1, "pc"),
    ("brg-6205-2rs", "Deep Groove Ball Bearing 6205-2RS", "Bearings", "25 x 52 x 15 mm · rubber sealed", 185.0, "pc"),
    ("brg-6204-zz", "Deep Groove Ball Bearing 6204-ZZ", "Bearings", "20 x 47 x 14 mm · metal shield", 150.0, "pc"),
    ("brg-ucp205", "Pillow Block Bearing UCP205", "Bearings", "25 mm bore · cast iron housing", 520.0, "pc"),
    ("mot-1hp-3ph", "Induction Motor 1 HP, 3-Phase, 1440 RPM", "Motors", "0.75 kW · 415 V · foot mount · IE2", 7800.0, "pc"),
    ("mot-0.5hp-1ph", "Induction Motor 0.5 HP, Single Phase", "Motors", "0.37 kW · 230 V · 1440 RPM", 4900.0, "pc"),
    ("mot-nema23", "Stepper Motor NEMA 23, 1.9 Nm", "Motors", "1.8° step · 2.8 A · 8 mm shaft", 2350.0, "pc"),
    ("mot-servo-750w", "AC Servo Motor 750 W with Drive", "Motors", "2.4 Nm · 3000 RPM · 17-bit encoder", 12500.0, "set"),
    ("sns-prox-m12", "Inductive Proximity Sensor M12, PNP NO", "Sensors", "4 mm range · 10-30 V DC · 2 m cable", 640.0, "pc"),
    ("sns-photo-diff", "Photoelectric Sensor, Diffuse, 300 mm", "Sensors", "PNP · M18 · 10-30 V DC", 980.0, "pc"),
    ("sns-temp-pt100", "RTD Temperature Sensor PT100, 100 mm", "Sensors", "3-wire · SS316 probe · -50 to 250 °C", 560.0, "pc"),
    ("plc-16io", "PLC CPU Module, 16 I/O, 24 V DC", "Automation", "8 DI / 8 DO relay · Ethernet", 14800.0, "pc"),
    ("psu-24v-5a", "SMPS Power Supply 24 V DC, 5 A", "Automation", "120 W · DIN rail", 1650.0, "pc"),
    ("relay-24v-4c", "Industrial Relay 24 V DC, 4 C/O with Base", "Automation", "5 A contacts · LED", 310.0, "pc"),
    ("cyl-32x100", "Pneumatic Cylinder 32 x 100 mm", "Pneumatics", "ISO 6432 · double acting · magnetic", 2100.0, "pc"),
    ("valve-52-sol", "Solenoid Valve 5/2, 1/4\" BSP, 24 V DC", "Pneumatics", "single coil · spring return", 1450.0, "pc"),
    ("sheet-ms-2mm", "MS Sheet 2 mm, 4 x 8 ft", "Raw Material", "IS 2062 · hot rolled", 4300.0, "sheet"),
    ("sheet-ss304-1mm", "SS 304 Sheet 1 mm, 4 x 8 ft", "Raw Material", "2B finish · cold rolled", 9800.0, "sheet"),
    ("alu-4040-1m", "Aluminium Profile 40 x 40, 1 m", "Raw Material", "T-slot 8 · anodised", 690.0, "pc"),
    ("belt-a42", "V-Belt A42", "Power Transmission", "13 x 8 mm · 1067 mm pitch length", 210.0, "pc"),
    ("rod-e6013", "Welding Electrode E6013, 3.15 mm (5 kg)", "Consumables", "general purpose · AWS A5.1", 1150.0, "pack"),
    ("oil-cut-5l", "Soluble Cutting Oil, 5 L", "Consumables", "mix 1:20 · anti-rust", 1400.0, "can"),
    ("gloves-cut5", "Cut-Resistant Gloves Level 5 (pack of 12)", "Safety", "EN 388 · PU coated", 1900.0, "pack"),
    ("drill-hss-set", "HSS Drill Bit Set, 1-13 mm (25 pcs)", "Tools", "DIN 338 · metal case", 1350.0, "set"),
]

SUPPLIERS = {
    "bbi": {
        "id": "bbi", "name": "Bolt & Beam Industrial", "short": "BBI", "city": "Pune",
        "tagline": "Fasteners · Bearings · MRO since 1987", "price_factor": 0.93, "lead": (5, 9),
        "rating": 4.3, "color": "#1f4e8c", "accent": "#f28c28",
        # parts this supplier does not stock at all
        "skip": {"plc-16io", "mot-servo-750w", "sns-photo-diff"},
    },
    "apex": {
        "id": "apex", "name": "Apex Components", "short": "APEX", "city": "Bengaluru",
        "tagline": "Automation & industrial supplies, delivered fast", "price_factor": 1.06, "lead": (1, 3),
        "rating": 4.6, "color": "#0f766e", "accent": "#14b8a6",
        "skip": {"sheet-ms-2mm", "rod-e6013", "washer-m8-flat"},
    },
}


def _catalog(sid: str) -> list[dict]:
    s = SUPPLIERS[sid]
    rng = random.Random(f"catalog-{sid}")
    items = []
    for i, (key, name, cat, spec, base, unit) in enumerate(PARTS):
        if key in s["skip"]:
            continue
        price = round(base * s["price_factor"] * rng.uniform(0.95, 1.05), 2)
        stock = rng.choice([0, 25, 60, 150, 400, 1200, 3000]) if base < 50 else rng.choice([0, 3, 8, 15, 40, 120])
        lead = rng.randint(*s["lead"])
        # deliberate scenarios for the demo
        if sid == "apex" and key == "bolt-m8x30-ss":
            stock = 180  # Apex is fast but can't cover a large bolt order fully
        if sid == "bbi" and key == "brg-6205-2rs":
            lead = 9      # BBI is cheaper for bearings but slow
        if sid == "bbi" and key == "mot-nema23":
            stock = 0
        sku = f"{s['short']}-{1000 + i * 7}"
        tiers = [(1, price), (50, round(price * 0.94, 2)), (250, round(price * 0.88, 2))] if base < 600 else \
                [(1, price), (5, round(price * 0.96, 2)), (20, round(price * 0.92, 2))]
        items.append({"key": key, "sku": sku, "name": name, "category": cat, "spec": spec, "unit": unit,
                      "price": price, "tiers": tiers, "stock": stock, "lead_days": lead,
                      "moq": 10 if base < 10 else 1})
    return items


CATALOG = {sid: _catalog(sid) for sid in SUPPLIERS}


def unit_price(item: dict, qty: int) -> float:
    p = item["price"]
    for min_q, tp in item["tiers"]:
        if qty >= min_q:
            p = tp
    return p


def delivery_days(item: dict, qty: int) -> int:
    """Lead time grows by a week when the order is larger than what's in stock (back-order)."""
    return item["lead_days"] + (0 if qty <= item["stock"] else 7)


STOP = {"for", "the", "a", "an", "of", "and", "with", "mm", "pcs", "pc", "x"}


def _norm(text: str) -> list[str]:
    text = text.lower().replace("×", "x")
    toks = re.findall(r"[a-z]+\d*|\d+[a-z]*", text)
    out = []
    for t in toks:
        if t in STOP:
            continue
        out.append(t)
        m = re.match(r"m(\d+)x(\d+)", t)
        if m:
            out += [f"m{m.group(1)}", m.group(2)]
    return out


def search(sid: str, q: str) -> list[dict]:
    qt = _norm(q)
    if not qt:
        return CATALOG[sid][:12]
    scored = []
    for it in CATALOG[sid]:
        hay = set(_norm(f"{it['name']} {it['category']} {it['spec']} {it['key']} {it['sku']}"))
        hay |= {h.rstrip("s") for h in hay}
        score = sum(1 for t in qt if t in hay or t.rstrip("s") in hay)
        if score:
            scored.append((score, it))
    scored.sort(key=lambda x: -x[0])
    best = scored[0][0] if scored else 0
    return [it for sc, it in scored if sc >= max(1, best - 1)][:10]


# ───────────────────────── orders & carts ─────────────────────────
_lock = threading.Lock()
CARTS: dict[str, dict[str, int]] = {sid: {} for sid in SUPPLIERS}  # one demo account per supplier


def _orders_path(sid: str) -> Path:
    return STORE / f"orders_{sid}.json"


def load_orders(sid: str) -> list[dict]:
    p = _orders_path(sid)
    return json.loads(p.read_text()) if p.exists() else []


def _save_orders(sid: str, orders: list[dict]):
    _orders_path(sid).write_text(json.dumps(orders, indent=1))


def item_by_sku(sid: str, sku: str) -> dict:
    for it in CATALOG[sid]:
        if it["sku"] == sku:
            return it
    raise HTTPException(404, "Unknown product")


def inr(v: float) -> str:
    s = f"{v:,.2f}"
    whole, dec = s.split(".")
    digits = whole.replace(",", "")
    if len(digits) > 3:  # Indian grouping: 12,34,567
        head, tail = digits[:-3], digits[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        whole = f"{head},{tail}"
    return f"₹{whole}.{dec}"


# ───────────────────────── templates ─────────────────────────
BASE_BBI = """<!doctype html><html><head><meta charset="utf-8"><title>{% block title %}{% endblock %} · Bolt & Beam Industrial</title>
<style>
*{box-sizing:border-box} body{margin:0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1c2733;background:#eef1f5}
a{color:#1f4e8c;text-decoration:none} a:hover{text-decoration:underline}
.top{background:#1f4e8c;color:#fff} .top .in{max-width:1180px;margin:auto;display:flex;align-items:center;gap:18px;padding:10px 16px}
.logo{display:flex;align-items:center;gap:10px;font-weight:bold;font-size:20px;letter-spacing:.3px;color:#fff}
.logo b{background:#f28c28;color:#fff;padding:4px 7px;border-radius:3px;font-size:15px}
.search{flex:1;display:flex} .search input{flex:1;padding:9px 10px;border:0;border-radius:3px 0 0 3px;font-size:14px}
.search button{background:#f28c28;color:#fff;border:0;padding:0 18px;font-weight:bold;border-radius:0 3px 3px 0;cursor:pointer}
.nav{background:#163a69;color:#c9d7ea;font-size:13px} .nav .in{max-width:1180px;margin:auto;padding:7px 16px;display:flex;gap:20px}
.nav a{color:#dbe6f5} .acct{margin-left:auto;color:#fff;font-size:12.5px}
.cartlink{color:#fff;font-weight:bold;background:#f28c28;padding:7px 12px;border-radius:3px}
.wrap{max-width:1180px;margin:18px auto;padding:0 16px}
.box{background:#fff;border:1px solid #d3dae3;border-radius:4px;padding:16px;margin-bottom:14px}
h1{font-size:20px;margin:0 0 10px} h2{font-size:16px;margin:0 0 10px}
table{border-collapse:collapse;width:100%} th{background:#e3e9f1;text-align:left;font-size:12.5px;padding:8px;border:1px solid #d3dae3}
td{padding:8px;border:1px solid #e1e6ed;vertical-align:top}
.btn{display:inline-block;background:#f28c28;color:#fff;border:0;padding:9px 16px;font-weight:bold;border-radius:3px;cursor:pointer;font-size:14px}
.btn.blue{background:#1f4e8c} .muted{color:#66768a;font-size:12.5px} .ok{color:#1d7a35;font-weight:bold} .no{color:#b3261e;font-weight:bold}
input[type=number],input[type=text],input[type=date],textarea{padding:7px 8px;border:1px solid #b9c4d1;border-radius:3px;font-size:14px}
.crumbs{font-size:12.5px;color:#66768a;margin-bottom:10px} .flash{background:#e6f4ea;border:1px solid #9fd3ac;padding:10px 12px;border-radius:3px;margin-bottom:12px}
.foot{text-align:center;color:#8593a5;font-size:12px;padding:30px}
</style></head><body>
<div class="top"><div class="in"><a class="logo" href="/suppliers/bbi/" data-testid="home"><b>B&B</b> Bolt &amp; Beam Industrial</a>
<form class="search" action="/suppliers/bbi/search" method="get"><input name="q" data-testid="search-input" placeholder="Search by part name, size or SKU…" value="{{ q or '' }}"><button data-testid="search-button">SEARCH</button></form>
<a class="cartlink" href="/suppliers/bbi/cart" data-testid="cart-link">Cart ({{ cart_count }})</a></div></div>
<div class="nav"><div class="in"><a href="/suppliers/bbi/">Catalog</a><a href="/suppliers/bbi/orders" data-testid="orders-link">My Orders</a><span>Fasteners</span><span>Bearings</span><span>Motors</span><span>Raw Material</span>
<span class="acct">Account: {{ customer }} · Net-30 terms</span></div></div>
<div class="wrap">{% block body %}{% endblock %}</div><div class="foot">Bolt &amp; Beam Industrial · Pune · GSTIN 27ABCDE1234F1Z5 (demo)</div></body></html>"""

BASE_APEX = """<!doctype html><html><head><meta charset="utf-8"><title>{% block title %}{% endblock %} · Apex Components</title>
<style>
*{box-sizing:border-box} body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:14.5px;color:#0f172a;background:#f6f8f7}
a{color:#0f766e;text-decoration:none}
.top{background:#0b1f1d;color:#e6fffb} .top .in{max-width:1180px;margin:auto;display:flex;align-items:center;gap:22px;padding:14px 20px}
.logo{display:flex;align-items:center;gap:9px;font-weight:800;font-size:19px;color:#e6fffb;letter-spacing:-.3px}
.logo i{width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#14b8a6,#84cc16);display:inline-block}
.search{flex:1;display:flex;background:#16302d;border-radius:999px;padding:4px} .search input{flex:1;background:transparent;border:0;color:#e6fffb;padding:8px 14px;font-size:14.5px;outline:none}
.search button{background:#14b8a6;color:#04211e;border:0;padding:8px 18px;border-radius:999px;font-weight:700;cursor:pointer}
.navl{display:flex;gap:16px;align-items:center} .navl a{color:#a7f3e9;font-weight:500}
.cartlink{background:#14b8a6;color:#04211e!important;padding:8px 14px;border-radius:999px;font-weight:700}
.wrap{max-width:1180px;margin:26px auto;padding:0 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}
.card{background:#fff;border:1px solid #e2e8e6;border-radius:16px;padding:18px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.card h3{margin:6px 0 4px;font-size:15.5px;line-height:1.3} .pill{display:inline-block;background:#ecfdf8;color:#0f766e;border-radius:999px;padding:3px 9px;font-size:11.5px;font-weight:600}
.price{font-size:20px;font-weight:800;margin-top:10px} .muted{color:#64748b;font-size:13px}
h1{font-size:24px;letter-spacing:-.4px;margin:0 0 14px} h2{font-size:17px;margin:0 0 12px}
.btn{display:inline-block;background:#0f766e;color:#fff;border:0;padding:11px 18px;border-radius:12px;font-weight:700;cursor:pointer;font-size:14.5px}
.btn.light{background:#ecfdf8;color:#0f766e}
table{border-collapse:collapse;width:100%} th{text-align:left;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:#64748b;padding:10px;border-bottom:1px solid #e2e8e6}
td{padding:12px 10px;border-bottom:1px solid #eef2f1}
input[type=number],input[type=text],input[type=date],textarea{padding:10px 12px;border:1px solid #cbd5d1;border-radius:10px;font-size:14.5px}
.ok{color:#15803d;font-weight:600} .no{color:#b91c1c;font-weight:600}
.flash{background:#ecfdf8;border:1px solid #99f6e4;padding:12px 14px;border-radius:12px;margin-bottom:14px}
.foot{text-align:center;color:#94a3b8;font-size:12.5px;padding:34px}
</style></head><body>
<div class="top"><div class="in"><a class="logo" href="/suppliers/apex/" data-testid="home"><i></i>Apex Components</a>
<form class="search" action="/suppliers/apex/search" method="get"><input name="q" data-testid="search-input" placeholder="What do you need today?" value="{{ q or '' }}"><button data-testid="search-button">Search</button></form>
<div class="navl"><a href="/suppliers/apex/orders" data-testid="orders-link">Orders</a><a class="cartlink" href="/suppliers/apex/cart" data-testid="cart-link">Cart · {{ cart_count }}</a></div></div></div>
<div class="wrap">{% block body %}{% endblock %}</div><div class="foot">Apex Components · Bengaluru · Signed in as {{ customer }}</div></body></html>"""

PAGES = {
    # ---------- BBI ----------
    "bbi_home.html": """{% extends "bbi_base.html" %}{% block title %}Catalog{% endblock %}{% block body %}
<div class="box"><h1>Industrial Catalog</h1><p class="muted">{{ items|length }} stocked lines · quantity pricing · dispatch from Pune</p>
<table><tr><th>SKU</th><th>Description</th><th>Category</th><th>From</th><th>Stock</th></tr>
{% for it in items %}<tr><td>{{ it.sku }}</td><td><a href="/suppliers/bbi/p/{{ it.sku }}">{{ it.name }}</a></td><td>{{ it.category }}</td><td>{{ inr(it.tiers[-1][1]) }}</td><td>{{ it.stock }}</td></tr>{% endfor %}</table></div>{% endblock %}""",
    "bbi_search.html": """{% extends "bbi_base.html" %}{% block title %}Search{% endblock %}{% block body %}
<div class="crumbs">Catalog › Search results for “{{ q }}”</div>
<div class="box"><h1>{{ items|length }} result(s) for “{{ q }}”</h1>
<table data-testid="results"><tr><th>SKU</th><th>Description</th><th>Unit price</th><th>Qty breaks</th><th>In stock</th><th>Lead time</th><th></th></tr>
{% for it in items %}<tr data-testid="result-row" data-sku="{{ it.sku }}" data-offer='{{ offer(it)|tojson }}'>
<td>{{ it.sku }}</td><td><a data-testid="result-link" href="/suppliers/bbi/p/{{ it.sku }}">{{ it.name }}</a><div class="muted">{{ it.spec }}</div></td>
<td>{{ inr(it.price) }} / {{ it.unit }}</td><td class="muted">{% for q,p in it.tiers[1:] %}{{ q }}+ : {{ inr(p) }}<br>{% endfor %}</td>
<td>{% if it.stock %}<span class="ok">{{ it.stock }}</span>{% else %}<span class="no">Out of stock</span>{% endif %}</td><td>{{ it.lead_days }} days</td>
<td><a class="btn blue" href="/suppliers/bbi/p/{{ it.sku }}">View</a></td></tr>{% endfor %}</table>
{% if not items %}<p>No matching parts. Try a different description.</p>{% endif %}</div>{% endblock %}""",
    "bbi_product.html": """{% extends "bbi_base.html" %}{% block title %}{{ it.name }}{% endblock %}{% block body %}
<div class="crumbs">Catalog › {{ it.category }} › {{ it.sku }}</div>
<div class="box" style="display:flex;gap:24px"><div style="flex:1"><h1 data-testid="product-name">{{ it.name }}</h1>
<p class="muted">SKU {{ it.sku }} · {{ it.spec }}</p>
<table style="width:auto"><tr><th>Quantity</th><th>Unit price</th></tr>{% for q,p in it.tiers %}<tr><td>{{ q }}+</td><td>{{ inr(p) }}</td></tr>{% endfor %}</table>
<p>Stock: {% if it.stock %}<span class="ok">{{ it.stock }} {{ it.unit }}</span>{% else %}<span class="no">Out of stock (back-order +7 days)</span>{% endif %} · Lead time {{ it.lead_days }} working days · MOQ {{ it.moq }}</p></div>
<div style="width:300px;background:#f6f8fb;border:1px solid #d3dae3;padding:16px;border-radius:4px">
<form method="post" action="/suppliers/bbi/cart/add"><input type="hidden" name="sku" value="{{ it.sku }}">
<label>Quantity<br><input type="number" name="qty" min="{{ it.moq }}" value="{{ it.moq }}" data-testid="qty-input" style="width:120px"></label><br><br>
<button class="btn" data-testid="add-to-cart">ADD TO CART</button></form></div></div>{% endblock %}""",
    "bbi_cart.html": """{% extends "bbi_base.html" %}{% block title %}Cart{% endblock %}{% block body %}
{% if flash %}<div class="flash" data-testid="flash">{{ flash }}</div>{% endif %}
<div class="box"><h1>Shopping Cart</h1>{% if lines %}<table><tr><th>SKU</th><th>Item</th><th>Qty</th><th>Unit</th><th>Line total</th></tr>
{% for l in lines %}<tr><td>{{ l.sku }}</td><td>{{ l.name }}</td><td>{{ l.qty }}</td><td>{{ inr(l.unit_price) }}</td><td>{{ inr(l.total) }}</td></tr>{% endfor %}
<tr><td colspan="4" style="text-align:right"><b>Subtotal</b></td><td><b>{{ inr(total) }}</b></td></tr></table><br>
<a class="btn" href="/suppliers/bbi/checkout" data-testid="checkout-button">PROCEED TO CHECKOUT</a>{% else %}<p>Your cart is empty.</p>{% endif %}</div>{% endblock %}""",
    "bbi_checkout.html": """{% extends "bbi_base.html" %}{% block title %}Checkout{% endblock %}{% block body %}
<div class="box"><h1>Checkout</h1><form method="post" action="/suppliers/bbi/checkout">
<table style="width:auto"><tr><td>Bill to</td><td>{{ customer }}</td></tr>
<tr><td>Your PO reference</td><td><input type="text" name="po_ref" data-testid="po-ref" required></td></tr>
<tr><td>Required by</td><td><input type="date" name="need_by" data-testid="need-by"></td></tr>
<tr><td>Delivery note</td><td><textarea name="note" rows="2" cols="40" data-testid="note"></textarea></td></tr>
<tr><td>Order total</td><td><b>{{ inr(total) }}</b> + GST</td></tr></table><br>
<button class="btn" data-testid="place-order">PLACE ORDER</button></form></div>{% endblock %}""",
    "bbi_done.html": """{% extends "bbi_base.html" %}{% block title %}Order placed{% endblock %}{% block body %}
<div class="box"><div class="flash">Thank you! Your order has been received.</div>
<h1>Order <span data-testid="order-id">{{ o.id }}</span> confirmed</h1><p>PO reference {{ o.po_ref }} · {{ o.lines|length }} line(s) · total <b>{{ inr(o.total) }}</b> · expected dispatch by <b>{{ o.eta }}</b></p>
<a class="btn blue" href="/suppliers/bbi/orders" data-testid="orders-link-2">View my orders</a></div>{% endblock %}""",
    "bbi_orders.html": """{% extends "bbi_base.html" %}{% block title %}My Orders{% endblock %}{% block body %}
<div class="box"><h1>My Orders</h1><table data-testid="orders-table"><tr><th>Order</th><th>Placed</th><th>PO ref</th><th>Items</th><th>Total</th><th>ETA</th><th>Status</th></tr>
{% for o in orders %}<tr data-testid="order-row" data-order='{{ o|tojson }}'><td><b>{{ o.id }}</b></td><td>{{ o.placed }}</td><td>{{ o.po_ref }}</td>
<td>{% for l in o.lines %}{{ l.qty }} × {{ l.name }}<br>{% endfor %}</td><td>{{ inr(o.total) }}</td><td>{{ o.eta }}</td><td class="ok">{{ o.status }}</td></tr>{% endfor %}</table>
{% if not orders %}<p class="muted">No orders yet.</p>{% endif %}</div>{% endblock %}""",
    # ---------- APEX ----------
    "apex_home.html": """{% extends "apex_base.html" %}{% block title %}Shop{% endblock %}{% block body %}
<h1>Everything for the shop floor</h1><p class="muted" style="margin-top:-8px">Same-week delivery across Karnataka, Tamil Nadu &amp; Maharashtra</p><br>
<div class="grid">{% for it in items %}<div class="card"><span class="pill">{{ it.category }}</span><h3><a href="/suppliers/apex/p/{{ it.sku }}">{{ it.name }}</a></h3>
<div class="muted">{{ it.spec }}</div><div class="price">{{ inr(it.price) }}</div><div class="muted">{{ it.lead_days }}-day delivery</div></div>{% endfor %}</div>{% endblock %}""",
    "apex_search.html": """{% extends "apex_base.html" %}{% block title %}Search{% endblock %}{% block body %}
<h1>Results for “{{ q }}”</h1><div class="grid" data-testid="results">{% for it in items %}
<div class="card" data-testid="result-row" data-sku="{{ it.sku }}" data-offer='{{ offer(it)|tojson }}'><span class="pill">{{ it.category }}</span>
<h3><a data-testid="result-link" href="/suppliers/apex/p/{{ it.sku }}">{{ it.name }}</a></h3><div class="muted">{{ it.spec }}</div>
<div class="price">{{ inr(it.price) }} <span class="muted">/ {{ it.unit }}</span></div>
<div class="muted">{% if it.stock %}<span class="ok">● {{ it.stock }} in stock</span>{% else %}<span class="no">● Sold out</span>{% endif %} · ships in {{ it.lead_days }} day(s)</div></div>
{% endfor %}</div>{% if not items %}<p class="muted">Nothing found. Try another search.</p>{% endif %}{% endblock %}""",
    "apex_product.html": """{% extends "apex_base.html" %}{% block title %}{{ it.name }}{% endblock %}{% block body %}
<div class="card" style="display:flex;gap:30px;padding:26px"><div style="flex:1"><span class="pill">{{ it.category }}</span>
<h1 style="margin-top:10px" data-testid="product-name">{{ it.name }}</h1><div class="muted">{{ it.sku }} · {{ it.spec }}</div>
<div class="price" style="font-size:28px">{{ inr(it.price) }}</div>
<div class="muted">Bulk: {% for q,p in it.tiers[1:] %}{{ q }}+ at {{ inr(p) }}{% if not loop.last %} · {% endif %}{% endfor %}</div><br>
<div>{% if it.stock %}<span class="ok">● {{ it.stock }} in stock</span>{% else %}<span class="no">● Sold out, restock in 7 days</span>{% endif %} · ships in {{ it.lead_days }} day(s)</div></div>
<div style="width:280px;background:#f6f8f7;border-radius:14px;padding:18px"><form method="post" action="/suppliers/apex/cart/add"><input type="hidden" name="sku" value="{{ it.sku }}">
<div class="muted">Quantity</div><input type="number" name="qty" min="{{ it.moq }}" value="{{ it.moq }}" data-testid="qty-input" style="width:100%;margin:6px 0 14px">
<button class="btn" style="width:100%" data-testid="add-to-cart">Add to cart</button></form></div></div>{% endblock %}""",
    "apex_cart.html": """{% extends "apex_base.html" %}{% block title %}Cart{% endblock %}{% block body %}
{% if flash %}<div class="flash" data-testid="flash">{{ flash }}</div>{% endif %}<h1>Your cart</h1>
<div class="card">{% if lines %}<table><tr><th>Item</th><th>Qty</th><th>Price</th><th>Total</th></tr>
{% for l in lines %}<tr><td>{{ l.name }}<div class="muted">{{ l.sku }}</div></td><td>{{ l.qty }}</td><td>{{ inr(l.unit_price) }}</td><td>{{ inr(l.total) }}</td></tr>{% endfor %}</table>
<div style="display:flex;justify-content:space-between;align-items:center;margin-top:18px"><div class="price">{{ inr(total) }}</div>
<a class="btn" href="/suppliers/apex/checkout" data-testid="checkout-button">Checkout →</a></div>{% else %}<p class="muted">Cart is empty.</p>{% endif %}</div>{% endblock %}""",
    "apex_checkout.html": """{% extends "apex_base.html" %}{% block title %}Checkout{% endblock %}{% block body %}
<h1>Checkout</h1><div class="card" style="max-width:560px"><form method="post" action="/suppliers/apex/checkout">
<div class="muted">Company</div><div style="margin:4px 0 14px;font-weight:600">{{ customer }}</div>
<div class="muted">Purchase order number</div><input type="text" name="po_ref" data-testid="po-ref" required style="width:100%;margin:6px 0 14px">
<div class="muted">Needed by</div><input type="date" name="need_by" data-testid="need-by" style="width:100%;margin:6px 0 14px">
<div class="muted">Notes for the warehouse</div><textarea name="note" rows="2" data-testid="note" style="width:100%;margin:6px 0 14px"></textarea>
<div style="display:flex;justify-content:space-between;align-items:center"><div class="price">{{ inr(total) }}</div>
<button class="btn" data-testid="place-order">Place order</button></div></form></div>{% endblock %}""",
    "apex_done.html": """{% extends "apex_base.html" %}{% block title %}Order confirmed{% endblock %}{% block body %}
<div class="card" style="max-width:620px;margin:auto;text-align:center;padding:36px"><div style="font-size:40px">✓</div>
<h1>Order <span data-testid="order-id">{{ o.id }}</span> confirmed</h1><p class="muted">PO {{ o.po_ref }} · {{ inr(o.total) }} · arriving by {{ o.eta }}</p>
<a class="btn light" href="/suppliers/apex/orders" data-testid="orders-link-2">Track orders</a></div>{% endblock %}""",
    "apex_orders.html": """{% extends "apex_base.html" %}{% block title %}Orders{% endblock %}{% block body %}
<h1>Orders</h1><div class="card"><table data-testid="orders-table"><tr><th>Order</th><th>Date</th><th>PO</th><th>Items</th><th>Total</th><th>Arrives</th><th>Status</th></tr>
{% for o in orders %}<tr data-testid="order-row" data-order='{{ o|tojson }}'><td><b>{{ o.id }}</b></td><td>{{ o.placed }}</td><td>{{ o.po_ref }}</td>
<td>{% for l in o.lines %}{{ l.qty }} × {{ l.name }}<br>{% endfor %}</td><td>{{ inr(o.total) }}</td><td>{{ o.eta }}</td><td class="ok">{{ o.status }}</td></tr>{% endfor %}</table>
{% if not orders %}<p class="muted">No orders yet.</p>{% endif %}</div>{% endblock %}""",
}
PAGES["bbi_base.html"] = BASE_BBI
PAGES["apex_base.html"] = BASE_APEX
ENV = Environment(loader=DictLoader(PAGES), autoescape=select_autoescape(["html"]))
ENV.globals.update(inr=inr, customer=CUSTOMER)


def offer(it: dict) -> dict:
    return {k: it[k] for k in ("sku", "key", "name", "price", "tiers", "stock", "lead_days", "moq", "unit")}


ENV.globals["offer"] = offer


def render(sid: str, page: str, **ctx) -> HTMLResponse:
    cart_count = sum(CARTS[sid].values())
    return HTMLResponse(ENV.get_template(f"{sid}_{page}.html").render(cart_count=cart_count, **ctx))


def cart_lines(sid: str) -> tuple[list[dict], float]:
    lines = []
    for sku, qty in CARTS[sid].items():
        it = item_by_sku(sid, sku)
        up = unit_price(it, qty)
        lines.append({"sku": sku, "key": it["key"], "name": it["name"], "qty": qty, "unit_price": up,
                      "total": round(up * qty, 2), "eta_days": delivery_days(it, qty)})
    return lines, round(sum(l["total"] for l in lines), 2)


# ───────────────────────── routes ─────────────────────────
router = APIRouter()


def _sid(sid: str) -> str:
    if sid not in SUPPLIERS:
        raise HTTPException(404, "Unknown supplier")
    return sid


@router.get("/suppliers/{sid}/", response_class=HTMLResponse)
def home(sid: str):
    return render(_sid(sid), "home", items=CATALOG[sid], q="")


@router.get("/suppliers/{sid}/search", response_class=HTMLResponse)
def do_search(sid: str, q: str = ""):
    return render(_sid(sid), "search", items=search(sid, q), q=q)


@router.get("/suppliers/{sid}/p/{sku}", response_class=HTMLResponse)
def product(sid: str, sku: str):
    return render(_sid(sid), "product", it=item_by_sku(sid, sku), q="")


@router.post("/suppliers/{sid}/cart/add")
def cart_add(sid: str, sku: str = Form(...), qty: int = Form(...)):
    _sid(sid)
    it = item_by_sku(sid, sku)
    qty = max(qty, it["moq"])
    with _lock:
        CARTS[sid][sku] = CARTS[sid].get(sku, 0) + qty
    return RedirectResponse(f"/suppliers/{sid}/cart?added={sku}", status_code=303)


@router.get("/suppliers/{sid}/cart", response_class=HTMLResponse)
def cart(sid: str, added: str = ""):
    lines, total = cart_lines(_sid(sid))
    flash = f"Added {item_by_sku(sid, added)['name']} to your cart." if added else ""
    return render(sid, "cart", lines=lines, total=total, flash=flash, q="")


@router.get("/suppliers/{sid}/checkout", response_class=HTMLResponse)
def checkout_page(sid: str):
    lines, total = cart_lines(_sid(sid))
    return render(sid, "checkout", lines=lines, total=total, q="")


@router.post("/suppliers/{sid}/checkout")
def checkout(sid: str, po_ref: str = Form(...), need_by: str = Form(""), note: str = Form("")):
    _sid(sid)
    with _lock:
        lines, total = cart_lines(sid)
        if not lines:
            return RedirectResponse(f"/suppliers/{sid}/cart", status_code=303)
        orders = load_orders(sid)
        oid = f"{SUPPLIERS[sid]['short']}-{50231 + len(orders) * 17 if sid == 'bbi' else 8812 + len(orders) * 3}"
        eta = date.today() + timedelta(days=max(l["eta_days"] for l in lines))
        o = {"id": oid, "placed": time.strftime("%Y-%m-%d %H:%M"), "po_ref": po_ref, "need_by": need_by, "note": note,
             "lines": lines, "total": total, "eta": eta.isoformat(), "status": "Confirmed", "supplier": sid}
        orders.insert(0, o)
        _save_orders(sid, orders)
        CARTS[sid] = {}
    return RedirectResponse(f"/suppliers/{sid}/order/{oid}", status_code=303)


@router.get("/suppliers/{sid}/order/{oid}", response_class=HTMLResponse)
def order_done(sid: str, oid: str):
    o = next((o for o in load_orders(_sid(sid)) if o["id"] == oid), None)
    if not o:
        raise HTTPException(404, "Unknown order")
    return render(sid, "done", o=o, q="")


@router.get("/suppliers/{sid}/orders", response_class=HTMLResponse)
def orders_page(sid: str):
    return render(_sid(sid), "orders", orders=load_orders(sid), q="")


@router.get("/suppliers/{sid}", include_in_schema=False)
def home_noslash(sid: str):
    return RedirectResponse(f"/suppliers/{_sid(sid)}/")
