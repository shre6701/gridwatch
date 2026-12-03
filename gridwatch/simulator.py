"""Fake device data with known (planted) problems, to test the pipeline before hardware.

python -m gridwatch.simulator --url http://localhost:8000 --token <device_token> --days 30
"""
import argparse
import math
import random
import time


def generate(days=7, interval=60, seed=1, end=None):
    """Returns (readings, truth). truth lists the planted outages and Wi-Fi gaps."""
    rnd = random.Random(seed)
    end = end or time.time()
    start = end - days * 86400
    outages, wifi_gaps = [], []
    t = start + 3600
    while t < end - 3600:
        t += rnd.uniform(6, 30) * 3600
        dur = rnd.choice([5, 15, 40, 90, 150]) * 60
        if t + dur < end:
            (outages if rnd.random() < 0.8 else wifi_gaps).append((t, t + dur))
        t += dur
    readings, ts, booted, energy = [], start, True, 0.0
    while ts < end:
        in_out = any(a <= ts < b for a, b in outages)
        in_gap = any(a <= ts < b for a, b in wifi_gaps)
        if in_out:
            booted = True  # device loses power; next reading will be a boot
        elif not in_gap:
            hour = (ts / 3600 + 5.5) % 24  # IST
            v = 232 + 4 * math.sin(hour / 24 * 2 * math.pi)
            if 18.5 <= hour < 22.5:     # evening peak: low voltage
                v -= 30
            if 1 <= hour < 4:          # late night: high voltage
                v += 25
            v += rnd.gauss(0, 2)
            cur = max(0.0, rnd.gauss(4, 1.5))
            p = v * cur * 0.9
            energy += p * interval / 3.6e6
            readings.append({"ts": round(ts, 1), "voltage": round(v, 1), "current": round(cur, 2),
                             "power": round(p, 1), "energy_kwh": round(energy, 4), "frequency": 50.0,
                             "boot": booted})
            booted = False
        ts += interval
    return readings, {"outages": outages, "wifi_gaps": wifi_gaps}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--token", required=True)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    import httpx
    rs, truth = generate(a.days, seed=a.seed)
    for i in range(0, len(rs), 2000):
        r = httpx.post(f"{a.url}/api/readings", json={"readings": rs[i:i + 2000]},
                       headers={"X-Device-Token": a.token}, timeout=60)
        r.raise_for_status()
    print(f"sent {len(rs)} readings; planted {len(truth['outages'])} outages, {len(truth['wifi_gaps'])} wifi gaps")


if __name__ == "__main__":
    main()
