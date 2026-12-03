"""Turns raw readings into events (outages, low/high voltage). Pure functions, no I/O,
so the same logic can later run on smart-meter data.

How outages are found:
  * measured: device keeps running on a small battery and reports ~0 V.
  * inferred: device goes silent, then comes back with boot=1 (it lost power and restarted).
  * a silence WITHOUT boot=1 is reported as 'no_data' (could be Wi-Fi/internet, not power).
Durations are conservative: an inferred outage starts one reading-interval after the last
reading, so we never overstate a cut. Overstating would destroy credibility with a DISCOM.
"""
from dataclasses import dataclass, field

NORMAL, LOW, HIGH, OUTAGE, NO_DATA = "normal", "low_voltage", "high_voltage", "outage", "no_data"


@dataclass
class Segment:
    start: float
    end: float
    state: str
    evidence: set = field(default_factory=set)
    vmin: float | None = None
    vmax: float | None = None

    @property
    def duration_s(self):
        return self.end - self.start


def classify(v, s):
    if v < s.outage_v:
        return OUTAGE
    if v < s.low_v:
        return LOW
    if v > s.high_v:
        return HIGH
    return NORMAL


def build_segments(readings, s, window_end=None):
    """readings: list of dicts sorted by ts. Returns merged list of Segments."""
    segs = []
    rs = sorted(readings, key=lambda r: r["ts"])
    for i, r in enumerate(rs):
        state = classify(r["voltage"], s)
        nxt = rs[i + 1] if i + 1 < len(rs) else None
        if nxt is None:
            end = r["ts"] + s.reading_interval_s
            if window_end is not None:
                end = min(end, window_end)
            gap_seg = None
        else:
            gap = nxt["ts"] - r["ts"]
            if gap <= s.gap_s:
                end, gap_seg = nxt["ts"], None
            else:
                end = r["ts"] + s.reading_interval_s
                if nxt.get("boot"):
                    gap_seg = Segment(end, nxt["ts"], OUTAGE, {"device_reboot"})
                else:
                    gap_seg = Segment(end, nxt["ts"], NO_DATA, {"silence"})
        ev = {"measured"} if state != NORMAL else set()
        segs.append(Segment(r["ts"], max(end, r["ts"]), state, ev, r["voltage"], r["voltage"]))
        if gap_seg:
            segs.append(gap_seg)
    return _merge(segs)


def _merge(segs):
    out = []
    for g in segs:
        if out and out[-1].state == g.state and abs(out[-1].end - g.start) < 1e-6:
            p = out[-1]
            p.end = g.end
            p.evidence |= g.evidence
            vals = [x for x in (p.vmin, g.vmin) if x is not None]
            p.vmin = min(vals) if vals else None
            vals = [x for x in (p.vmax, g.vmax) if x is not None]
            p.vmax = max(vals) if vals else None
        else:
            out.append(g)
    return out


def _absorb_blips(segments, s):
    """A low/high spell interrupted by a very short 'normal' blip is one spell, not two."""
    from dataclasses import replace
    out = []
    for g in (replace(x, evidence=set(x.evidence)) for x in segments):  # copies: never mutate caller's list
        if (len(out) >= 2 and g.state in (LOW, HIGH) and out[-1].state == NORMAL
                and out[-2].state == g.state and abs(out[-2].end - out[-1].start) < 1e-6
                and abs(out[-1].end - g.start) < 1e-6
                and out[-1].duration_s < s.min_quality_event_s):
            out.pop()
            p = out[-1]
            p.end, p.evidence = g.end, p.evidence | g.evidence
            p.vmin, p.vmax = min(p.vmin, g.vmin), max(p.vmax, g.vmax)
        else:
            out.append(g)
    return out


def events(segments, s):
    """Keep the abnormal segments that matter."""
    out = []
    for g in _absorb_blips(segments, s):
        if g.state == NORMAL:
            continue
        if g.state in (LOW, HIGH) and g.duration_s < s.min_quality_event_s:
            continue
        out.append({
            "type": g.state,
            "start": g.start,
            "end": g.end,
            "duration_min": round(g.duration_s / 60, 1),
            "evidence": sorted(g.evidence),
            "min_voltage": g.vmin,
            "max_voltage": g.vmax,
        })
    return out


def summarize(readings, s, start, end):
    segs = build_segments(readings, s, window_end=end)
    evs = events(segs, s)
    window = max(end - start, 1)
    covered = sum(g.duration_s for g in segs if g.state != NO_DATA)

    def total(t):
        return round(sum(e["duration_min"] for e in evs if e["type"] == t), 1)

    def count(t):
        return sum(1 for e in evs if e["type"] == t)

    volts = [r["voltage"] for r in readings if r["voltage"] >= s.outage_v]
    normal_s = sum(g.duration_s for g in segs if g.state == NORMAL)
    long_outages = [e for e in evs if e["type"] == OUTAGE and e["duration_min"] >= 60]
    return {
        "period_start": start,
        "period_end": end,
        "readings": len(readings),
        "data_coverage_pct": round(100 * min(covered, window) / window, 1),
        "outage_count": count(OUTAGE),
        "outage_minutes": total(OUTAGE),
        "outages_over_1h": len(long_outages),
        "longest_outage_min": max((e["duration_min"] for e in evs if e["type"] == OUTAGE), default=0),
        "low_voltage_count": count(LOW),
        "low_voltage_minutes": total(LOW),
        "high_voltage_count": count(HIGH),
        "high_voltage_minutes": total(HIGH),
        "no_data_minutes": total(NO_DATA),
        "min_voltage": min(volts) if volts else None,
        "max_voltage": max(volts) if volts else None,
        "avg_voltage": round(sum(volts) / len(volts), 1) if volts else None,
        "pct_time_voltage_ok": round(100 * normal_s / covered, 1) if covered else None,
        "events": evs,
    }
