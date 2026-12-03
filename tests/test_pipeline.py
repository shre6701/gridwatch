import time

import pytest
from fastapi.testclient import TestClient

from gridwatch import alerts, notify, report
from gridwatch.app import create_app
from gridwatch.config import Settings
from gridwatch.detector import summarize, build_segments, events
from gridwatch.simulator import generate


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=str(tmp_path / "t.db"), nvidia_api_key="", telegram_bot_token="", admin_token="")


def R(ts, v, boot=False):
    return {"ts": ts, "voltage": v, "boot": boot}


def test_inferred_outage_vs_wifi_gap(settings):
    t0 = 1_700_000_000
    rs = [R(t0 + i * 60, 230) for i in range(10)]
    rs += [R(t0 + 9 * 60 + 1800, 231, boot=True)]          # 30 min silence, then reboot -> outage
    rs += [R(rs[-1]["ts"] + 60 * i, 230) for i in range(1, 5)]
    last = rs[-1]["ts"]
    rs += [R(last + 900, 230)]                              # 15 min silence, no reboot -> no_data
    ev = events(build_segments(rs, settings), settings)
    kinds = [e["type"] for e in ev]
    assert kinds == ["outage", "no_data"]
    assert ev[0]["duration_min"] == 29.0                    # conservative: starts 1 interval after last reading
    assert ev[0]["evidence"] == ["device_reboot"]


def test_short_dip_ignored_long_dip_counted(settings):
    t0 = 1_700_000_000
    rs = [R(t0 + i * 60, 230) for i in range(5)]
    rs += [R(t0 + 300, 200)]                                # 1 min dip -> ignored
    rs += [R(t0 + 360 + i * 60, 230) for i in range(5)]
    rs += [R(t0 + 660 + i * 60, 195) for i in range(5)]     # 5 min low
    rs += [R(t0 + 960, 230)]
    ev = events(build_segments(rs, settings), settings)
    assert [e["type"] for e in ev] == ["low_voltage"]
    assert ev[0]["duration_min"] == 5.0 and ev[0]["min_voltage"] == 195


def test_measured_zero_volts_is_outage(settings):
    t0 = 1_700_000_000
    rs = [R(t0, 230), R(t0 + 60, 0), R(t0 + 120, 0), R(t0 + 180, 229)]
    ev = events(build_segments(rs, settings), settings)
    assert ev[0]["type"] == "outage" and ev[0]["evidence"] == ["measured"] and ev[0]["duration_min"] == 2.0


def test_empty(settings):
    s = summarize([], settings, 0, 86400)
    assert s["outage_count"] == 0 and s["data_coverage_pct"] == 0 and s["events"] == []


def test_simulator_planted_problems_are_found(settings):
    end = 1_700_000_000
    rs, truth = generate(days=30, seed=7, end=end)
    s = summarize(rs, settings, end - 30 * 86400, end)
    assert s["outage_count"] == len(truth["outages"])
    no_data = [e for e in s["events"] if e["type"] == "no_data"]
    assert len(no_data) == len(truth["wifi_gaps"])
    planted_min = sum(b - a for a, b in truth["outages"]) / 60
    assert abs(s["outage_minutes"] - planted_min) <= 2 * len(truth["outages"])  # within ~2 min each
    assert s["low_voltage_minutes"] > 0 and s["high_voltage_minutes"] > 0


def test_api_end_to_end(settings, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda site, text, st: sent.append(text))
    app = create_app(settings)
    db = app.state.db
    sid, token = db.add_site("Test Shop", "MG Road", "TestDISCOM", "123")
    c = TestClient(app)
    assert c.post("/api/readings", json={"readings": [{"voltage": 230}]}, headers={"X-Device-Token": "bad"}).status_code == 401
    now = time.time()
    rs, _ = generate(days=1.9, seed=3, end=now)
    r = c.post("/api/readings", json={"readings": rs[:4000]}, headers={"X-Device-Token": token})
    assert r.status_code == 200
    c.post("/api/readings", json={"readings": rs[4000:]}, headers={"X-Device-Token": token})
    s = c.get(f"/api/sites/{sid}/summary?days=2").json()
    assert s["readings"] == len(rs)
    letter = c.get(f"/api/sites/{sid}/complaint?days=2")
    assert letter.status_code == 200 and "123" in letter.text and letter.headers["x-generated-by"] == "template"
    assert str(s["outage_count"]) in letter.text
    page = c.get(f"/sites/{sid}?days=2")
    assert page.status_code == 200 and "<svg" in page.text
    future = c.post("/api/readings", json={"readings": [{"ts": now + 9999, "voltage": 230}]}, headers={"X-Device-Token": token})
    assert future.status_code == 400


def test_alert_flow(settings, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda site, text, st: sent.append(text))
    app = create_app(settings)
    db = app.state.db
    sid, _ = db.add_site("Shop")
    t0 = time.time() - 3600
    db.add_readings(sid, [R(t0 + i * 60, 230) for i in range(5)])
    alerts.on_readings(db, sid, settings, now=t0 + 300)
    alerts.watchdog(db, settings, now=t0 + 240 + 600)      # 10 min silent
    assert "possible power cut" in sent[-1]
    alerts.watchdog(db, settings, now=t0 + 240 + 700)      # no duplicate alert
    assert len(sent) == 1
    db.add_readings(sid, [R(t0 + 240 + 1200, 231, boot=True)])
    alerts.on_readings(db, sid, settings, now=t0 + 1500)
    assert "Power is back" in sent[-1]
    base = t0 + 1500
    db.add_readings(sid, [R(base + i * 60, 198) for i in range(4)])
    alerts.on_readings(db, sid, settings, now=base + 200)
    assert "LOW voltage" in sent[-1]
    db.add_readings(sid, [R(base + 300, 230)])
    alerts.on_readings(db, sid, settings, now=base + 300)
    assert "back to normal" in sent[-1]


def test_llm_output_rejected_if_numbers_changed(settings, monkeypatch):
    s2 = Settings(db_path=settings.db_path, nvidia_api_key="x")
    site = {"name": "A", "address": "B", "discom": "C", "consumer_no": "9"}
    end = 1_700_000_000
    rs, _ = generate(days=10, seed=2, end=end)
    summ = summarize(rs, s2, end - 10 * 86400, end)
    monkeypatch.setattr(report, "complete", lambda *a, **k: "There were 999 outages.")
    text, src = report.complaint(site, summ, s2)
    assert src == "template"
    good = report.template_complaint(report.key_facts(site, summ, s2.timezone))
    monkeypatch.setattr(report, "complete", lambda *a, **k: good)
    assert report.complaint(site, summ, s2)[1] == "llm"


def test_one_minute_blip_does_not_split_event(settings):
    t0 = 1_700_000_000
    rs = [R(t0 + i * 60, 260) for i in range(10)] + [R(t0 + 600, 250)] + [R(t0 + 660 + i * 60, 261) for i in range(10)] + [R(t0 + 1260, 230)]
    ev = events(build_segments(rs, settings), settings)
    assert [e["type"] for e in ev] == ["high_voltage"] and ev[0]["duration_min"] == 21.0


def test_events_do_not_mutate_segments_and_coverage_is_sane(settings):
    t0 = 1_700_000_000
    rs = [R(t0 + i * 60, 260) for i in range(10)] + [R(t0 + 600, 250)] + [R(t0 + 660 + i * 60, 261) for i in range(10)]
    segs = build_segments(rs, settings)
    before = [(g.start, g.end, g.state) for g in segs]
    events(segs, settings)
    assert [(g.start, g.end, g.state) for g in segs] == before
    s = summarize(rs, settings, t0, t0 + 3600)
    assert s["data_coverage_pct"] == round(100 * 1260 / 3600, 1)
