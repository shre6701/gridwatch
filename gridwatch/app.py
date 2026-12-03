"""HTTP server: device ingest, site dashboard, monthly report and complaint drafts."""
import asyncio
import html
import time
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import alerts, report
from .config import get_settings
from .db import DB
from .detector import summarize


class Reading(BaseModel):
    ts: float | None = None            # unix seconds; server time used if missing
    voltage: float = Field(ge=0, le=500)
    current: float | None = None
    power: float | None = None
    energy_kwh: float | None = None
    frequency: float | None = None
    boot: bool = False


class Batch(BaseModel):
    readings: list[Reading] = Field(min_length=1, max_length=5000)


def create_app(settings=None):
    settings = settings or get_settings()
    db = DB(settings.db_path)

    @asynccontextmanager
    async def lifespan(app):
        async def loop():
            while True:
                await asyncio.sleep(60)
                await asyncio.to_thread(alerts.watchdog, db, settings)
        task = asyncio.create_task(loop())
        yield
        task.cancel()

    app = FastAPI(title="GridWatch", lifespan=lifespan)
    app.state.db, app.state.settings = db, settings

    def check_admin(key):
        if settings.admin_token and key != settings.admin_token:
            raise HTTPException(401, "bad key")

    def window(days):
        end = time.time()
        return end - days * 86400, end

    # ---------------- device API ----------------
    @app.post("/api/readings")
    def ingest(batch: Batch, x_device_token: str = Header(...)):
        site = db.site_by_token(x_device_token)
        if not site:
            raise HTTPException(401, "unknown device token")
        now = time.time()
        rows = []
        for r in batch.readings:
            d = r.model_dump()
            d["ts"] = d["ts"] or now
            if d["ts"] > now + 300:
                raise HTTPException(400, "timestamp in the future - check device clock (NTP)")
            rows.append(d)
        db.add_readings(site["id"], rows)
        alerts.on_readings(db, site["id"], settings)
        return {"ok": True, "stored": len(rows)}

    # ---------------- reports ----------------
    @app.get("/api/sites/{site_id}/summary")
    def api_summary(site_id: int, days: int = Query(30, ge=1, le=366), key: str = ""):
        check_admin(key)
        if not db.site(site_id):
            raise HTTPException(404)
        start, end = window(days)
        return summarize(db.readings(site_id, start, end), settings, start, end)

    @app.get("/api/sites/{site_id}/complaint", response_class=PlainTextResponse)
    def api_complaint(site_id: int, days: int = Query(30, ge=1, le=366), lang: str = "English", key: str = ""):
        check_admin(key)
        site = db.site(site_id)
        if not site:
            raise HTTPException(404)
        start, end = window(days)
        s = summarize(db.readings(site_id, start, end), settings, start, end)
        text, source = report.complaint(site, s, settings, lang)
        return PlainTextResponse(text, headers={"X-Generated-By": source})

    # ---------------- dashboard ----------------
    @app.get("/", response_class=HTMLResponse)
    def home(key: str = ""):
        check_admin(key)
        rows = "".join(
            f"<li><a href='/sites/{s['id']}?key={html.escape(key)}'>{html.escape(s['name'])}</a></li>" for s in db.sites()
        )
        return _page("GridWatch sites", f"<h1>Sites</h1><ul>{rows or '<li>No sites yet</li>'}</ul>")

    @app.get("/sites/{site_id}", response_class=HTMLResponse)
    def site_page(site_id: int, days: int = Query(7, ge=1, le=366), key: str = ""):
        check_admin(key)
        site = db.site(site_id)
        if not site:
            raise HTTPException(404)
        start, end = window(days)
        rs = db.readings(site_id, start, end)
        s = summarize(rs, settings, start, end)
        tz = ZoneInfo(settings.timezone)
        fmt = lambda t: datetime.fromtimestamp(t, tz).strftime("%d %b %H:%M")
        s = {k: (int(v) if isinstance(v, float) and v.is_integer() else v) for k, v in s.items()}
        for e in s["events"]:
            e["duration_min"] = int(e["duration_min"]) if float(e["duration_min"]).is_integer() else e["duration_min"]
        cards = [
            ("Power cuts", s["outage_count"], f"{s['outage_minutes']} min total"),
            ("Longest cut", f"{s['longest_outage_min']} min", ""),
            ("Low voltage", f"{s['low_voltage_minutes']} min", f"lowest {s['min_voltage'] or '-'} V"),
            ("High voltage", f"{s['high_voltage_minutes']} min", f"highest {s['max_voltage'] or '-'} V"),
            ("Voltage OK", f"{s['pct_time_voltage_ok'] or '-'}%", "of measured time"),
            ("Data coverage", f"{s['data_coverage_pct']}%", "device online"),
        ]
        card_html = "".join(f"<div class=card><div class=k>{k}</div><div class=v>{v}</div><div class=n>{n}</div></div>" for k, v, n in cards)
        ev_rows = "".join(
            f"<tr><td>{e['type'].replace('_',' ')}</td><td>{fmt(e['start'])}</td><td>{fmt(e['end'])}</td>"
            f"<td>{e['duration_min']}</td><td>{e['min_voltage'] if e['type']=='low_voltage' else (e['max_voltage'] if e['type']=='high_voltage' else '')}</td>"
            f"<td>{', '.join(e['evidence'])}</td></tr>"
            for e in reversed(s["events"])
        )
        q = f"days={days}&key={html.escape(key)}"
        body = f"""
<h1>{html.escape(site['name'])}</h1>
<p class=muted>{html.escape(site['address'])} · {html.escape(site['discom'])} · last {days} days
 · <a href='?days=1&key={html.escape(key)}'>1d</a> <a href='?days=7&key={html.escape(key)}'>7d</a> <a href='?days=30&key={html.escape(key)}'>30d</a></p>
<div class=cards>{card_html}</div>
<h2>Voltage</h2>{_chart(rs, settings, start, end)}
<p class=muted>Green band = acceptable voltage ({settings.low_v:.0f}-{settings.high_v:.0f} V). Breaks in the line = no supply or no data.</p>
<p><a class=btn href='/api/sites/{site_id}/complaint?{q}'>Draft complaint letter</a>
<a class=btn href='/api/sites/{site_id}/complaint?{q}&lang=Hindi'>Hindi</a>
<a class=btn href='/api/sites/{site_id}/summary?{q}'>Raw data (JSON)</a></p>
<h2>Incidents</h2>
<table><tr><th>Type</th><th>From</th><th>To</th><th>Minutes</th><th>Volts</th><th>Evidence</th></tr>{ev_rows or '<tr><td colspan=6>None</td></tr>'}</table>
<p class=muted>Evidence: <b>measured</b> = device read it directly; <b>device_reboot</b> = device lost power and restarted;
<b>silence</b> = no data, cause unknown (not counted as a power cut).</p>"""
        return _page(site["name"], body)

    return app


def _chart(rs, s, start, end, w=900, h=220):
    if not rs:
        return "<p class=muted>No readings yet.</p>"
    # downsample to ~900 points
    step = max(1, len(rs) // w)
    pts = rs[::step]
    vlo, vhi = 170, 280   # zoom on the useful range; cuts show as breaks in the line
    x = lambda t: (t - start) / max(end - start, 1) * w
    y = lambda v: h - (min(max(v, vlo), vhi) - vlo) / (vhi - vlo) * h
    lines, cur = [], []
    for i, r in enumerate(pts):
        if cur and r["ts"] - pts[i - 1]["ts"] > s.gap_s * step:
            lines.append(cur); cur = []
        cur.append(f"{x(r['ts']):.1f},{y(r['voltage']):.1f}")
    lines.append(cur)
    poly = "".join(f"<polyline points='{' '.join(l)}' fill=none stroke=var(--line) stroke-width=1.2 />" for l in lines if l)
    band = f"<rect x=0 y={y(s.high_v):.1f} width={w} height={y(s.low_v)-y(s.high_v):.1f} fill=var(--band) />"
    labels = "".join(f"<text x=4 y={y(v)-3:.1f} class=lbl>{v:.0f} V</text>" for v in (s.low_v, s.high_v))
    return f"<svg viewBox='0 0 {w} {h}' width=100% role=img aria-label='voltage over time'>{band}{poly}{labels}</svg>"


def _page(title, body):
    return f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>
<title>{html.escape(title)}</title><style>
:root{{--bg:#fff;--fg:#1a1a1a;--muted:#666;--card:#f4f5f7;--line:#2563eb;--band:rgba(22,163,74,.12)}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111;--fg:#eee;--muted:#999;--card:#1d1f23;--line:#60a5fa;--band:rgba(74,222,128,.12)}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;max-width:960px;margin:0 auto;padding:16px}}
a{{color:var(--line)}} .muted{{color:var(--muted);font-size:13px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}}
.card{{background:var(--card);border-radius:10px;padding:12px}} .k{{font-size:12px;color:var(--muted)}} .v{{font-size:22px;font-weight:600}} .n{{font-size:12px;color:var(--muted)}}
table{{width:100%;border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}} td,th{{text-align:left;padding:6px;border-bottom:1px solid var(--card)}}
.btn{{display:inline-block;background:var(--card);padding:8px 12px;border-radius:8px;margin:4px 4px 0 0;text-decoration:none}}
.lbl{{font-size:11px;fill:var(--muted)}}
</style></head><body>{body}</body></html>"""


app = None  # created by `uvicorn gridwatch.app:make --factory`


def make():
    return create_app()
