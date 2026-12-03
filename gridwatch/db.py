"""SQLite storage. Fine for one server and a few hundred devices.
Move to TimescaleDB/ClickHouse when you pass roughly 1,000 devices."""
import secrets
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT DEFAULT '',
    discom TEXT DEFAULT '',
    consumer_no TEXT DEFAULT '',
    telegram_chat_id TEXT DEFAULT '',
    device_token TEXT UNIQUE NOT NULL,
    created_at REAL NOT NULL,
    -- alert state so we do not spam: 'normal' | 'silent' | 'low' | 'high'
    alert_state TEXT DEFAULT 'normal',
    alert_since REAL
);
CREATE TABLE IF NOT EXISTS readings (
    site_id INTEGER NOT NULL REFERENCES sites(id),
    ts REAL NOT NULL,            -- unix seconds (UTC), from device clock (NTP)
    voltage REAL NOT NULL,
    current REAL,
    power REAL,
    energy_kwh REAL,
    frequency REAL,
    boot INTEGER DEFAULT 0,      -- 1 = first reading after the device powered up
    received_at REAL NOT NULL,
    PRIMARY KEY (site_id, ts)
);
"""


class DB:
    def __init__(self, path: str):
        self.path = path
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # ---- sites -------------------------------------------------------
    def add_site(self, name, address="", discom="", consumer_no="", telegram_chat_id=""):
        token = secrets.token_urlsafe(24)
        with self.conn() as c:
            cur = c.execute(
                "INSERT INTO sites(name,address,discom,consumer_no,telegram_chat_id,device_token,created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (name, address, discom, consumer_no, telegram_chat_id, token, time.time()),
            )
            return cur.lastrowid, token

    def site_by_token(self, token):
        with self.conn() as c:
            return c.execute("SELECT * FROM sites WHERE device_token=?", (token,)).fetchone()

    def site(self, site_id):
        with self.conn() as c:
            return c.execute("SELECT * FROM sites WHERE id=?", (site_id,)).fetchone()

    def sites(self):
        with self.conn() as c:
            return c.execute("SELECT * FROM sites ORDER BY id").fetchall()

    def set_alert_state(self, site_id, state, since):
        with self.conn() as c:
            c.execute("UPDATE sites SET alert_state=?, alert_since=? WHERE id=?", (state, since, site_id))

    # ---- readings ----------------------------------------------------
    def add_readings(self, site_id, rows):
        now = time.time()
        with self.conn() as c:
            c.executemany(
                "INSERT OR IGNORE INTO readings(site_id,ts,voltage,current,power,energy_kwh,frequency,boot,received_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (site_id, r["ts"], r["voltage"], r.get("current"), r.get("power"),
                     r.get("energy_kwh"), r.get("frequency"), int(bool(r.get("boot"))), now)
                    for r in rows
                ],
            )

    def readings(self, site_id, start, end):
        with self.conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT ts,voltage,current,power,energy_kwh,frequency,boot FROM readings"
                " WHERE site_id=? AND ts>=? AND ts<? ORDER BY ts", (site_id, start, end))]

    def last_reading(self, site_id):
        with self.conn() as c:
            r = c.execute("SELECT * FROM readings WHERE site_id=? ORDER BY ts DESC LIMIT 1", (site_id,)).fetchone()
            return dict(r) if r else None
