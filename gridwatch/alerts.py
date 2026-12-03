"""Real-time alert state machine. Sends one alert when a problem starts and one when it ends."""
import time

from . import notify
from .detector import HIGH, LOW, NORMAL, OUTAGE, classify


def _mins(a, b):
    return round((b - a) / 60)


def on_readings(db, site_id, settings, now=None):
    """Call after new readings arrive for a site."""
    now = now or time.time()
    site = db.site(site_id)
    last = db.last_reading(site_id)
    if not last:
        return
    state = site["alert_state"] or "normal"
    since = site["alert_since"] or last["ts"]

    if state == "silent":
        recent = db.readings(site_id, since - settings.gap_s, now + 1)
        rebooted = any(r["boot"] for r in recent if r["ts"] >= since)
        if rebooted:
            msg = f"Power is back. Supply was cut for about {_mins(since, last['ts'])} min."
        else:
            msg = f"Device back online after {_mins(since, last['ts'])} min (it did not restart, so this was likely a Wi-Fi/internet gap, not a power cut)."
        notify.send(site, msg, settings)
        db.set_alert_state(site_id, "normal", last["ts"])
        state = "normal"

    cur = classify(last["voltage"], settings)
    if cur in (LOW, HIGH):
        # alert only if the problem has lasted long enough
        window = db.readings(site_id, last["ts"] - settings.min_quality_event_s, last["ts"] + 1)
        if window and all(classify(r["voltage"], settings) == cur for r in window) \
                and last["ts"] - window[0]["ts"] >= settings.min_quality_event_s - settings.reading_interval_s:
            want = "low" if cur == LOW else "high"
            if state != want:
                label = "LOW" if cur == LOW else "HIGH"
                notify.send(site, f"{label} voltage: {last['voltage']:.0f} V right now. Protect motors, fridges and ACs.", settings)
                db.set_alert_state(site_id, want, window[0]["ts"])
    elif cur == OUTAGE and state != "outage":
        notify.send(site, "Power cut detected (0 V measured).", settings)
        db.set_alert_state(site_id, "outage", last["ts"])
    elif cur == NORMAL and state in ("low", "high", "outage"):
        notify.send(site, f"Voltage back to normal ({last['voltage']:.0f} V) after {_mins(since, last['ts'])} min.", settings)
        db.set_alert_state(site_id, "normal", last["ts"])


def watchdog(db, settings, now=None):
    """Run every minute. Flags devices that have gone silent."""
    now = now or time.time()
    for site in db.sites():
        last = db.last_reading(site["id"])
        if not last or site["alert_state"] == "silent":
            continue
        if now - last["ts"] > settings.gap_s:
            started = last["ts"] + settings.reading_interval_s
            notify.send(site, "No data from the device for a few minutes - possible power cut (or Wi-Fi down). We'll confirm when it reconnects.", settings)
            db.set_alert_state(site["id"], "silent", started)
