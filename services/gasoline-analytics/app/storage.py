"""S7-owned SQLite catalogue and immutable price reports; integer milli-CAD."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import sqlite3
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

Fuel = Literal["regular_87", "midgrade_89", "premium_91", "premium_93", "diesel"]

class Station(BaseModel):
    model_config = ConfigDict(extra="forbid")
    station_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=300)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    available_fuel_types: list[Fuel] = Field(min_length=0, max_length=5)

def now_utc():
    return datetime.now(timezone.utc)

def stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

def quote(row, now):
    basis = row["observed_at"] or row["submitted_at"]
    return {
        "price_report_id": row["report_id"], "station_id": row["station_id"],
        "fuel_type": row["fuel"], "price_per_litre": row["price_milli"] / 1000,
        "currency": "CAD", "price_unit": "CAD/L", "observed_at": row["observed_at"],
        "submitted_at": row["submitted_at"], "freshness_basis": "observed_at" if row["observed_at"] else "submitted_at",
        "verification_status": "unverified", "source": "user_report", "data_status": "user_report",
        "is_live": False, "is_stale": now - datetime.fromisoformat(basis.replace("Z", "+00:00")) > timedelta(hours=24),
    }

class Store:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self, catalogue=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS catalog_metadata (
              singleton INTEGER PRIMARY KEY CHECK(singleton=1), source TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS stations (
              station_id TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL,
              latitude REAL NOT NULL, longitude REAL NOT NULL, fuels TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports (
              report_id TEXT PRIMARY KEY, station_id TEXT NOT NULL REFERENCES stations(station_id),
              fuel TEXT NOT NULL, price_milli INTEGER NOT NULL CHECK(price_milli BETWEEN 1 AND 20000),
              observed_at TEXT, submitted_at TEXT NOT NULL, owner TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS reports_latest ON reports(station_id, fuel, submitted_at DESC, report_id DESC);
            CREATE TABLE IF NOT EXISTS idempotency (
              owner TEXT NOT NULL, station_id TEXT NOT NULL, key TEXT NOT NULL, body TEXT NOT NULL,
              report_id TEXT NOT NULL REFERENCES reports(report_id), expires_at TEXT NOT NULL,
              PRIMARY KEY(owner, station_id, key));
            """)
        if catalogue:
            self.import_catalogue(catalogue)

    def import_catalogue(self, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        source = data["source"]
        if not isinstance(source, str) or not source.strip() or len(source) > 200:
            raise ValueError("Catalogue source is required")
        stations = [Station.model_validate(s) for s in data["stations"]]
        if any(not s.available_fuel_types for s in stations) and source != "OpenStreetMap contributors (ODbL)":
            raise ValueError("Catalogue fuel grades must be declared unless sourced from OpenStreetMap")
        if not stations or len({s.station_id for s in stations}) != len(stations):
            raise ValueError("Catalogue must contain unique stations")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("SELECT source FROM catalog_metadata WHERE singleton=1").fetchone()
            if old and old["source"] != source:
                raise ValueError("Catalogue source changed; use a separate database or explicit migration")
            conn.execute("INSERT OR IGNORE INTO catalog_metadata VALUES(1,?)", (source,))
            for s in stations:
                conn.execute("""INSERT INTO stations VALUES(?,?,?,?,?,?)
                    ON CONFLICT(station_id) DO UPDATE SET name=excluded.name,address=excluded.address,
                    latitude=excluded.latitude,longitude=excluded.longitude,fuels=excluded.fuels""",
                    (s.station_id,s.name,s.address,s.latitude,s.longitude,json.dumps(s.available_fuel_types)))

    def ready(self):
        try:
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT source FROM catalog_metadata WHERE singleton=1").fetchone()
                conn.execute("UPDATE catalog_metadata SET source=source WHERE singleton=1")
                return bool(row and conn.execute("SELECT 1 FROM stations LIMIT 1").fetchone())
        except sqlite3.Error:
            return False

    def snapshot(self):
        with self.connect() as conn:
            conn.execute("BEGIN")
            source = conn.execute("SELECT source FROM catalog_metadata WHERE singleton=1").fetchone()
            if not source:
                raise LookupError("No station catalogue configured")
            stations = conn.execute("SELECT * FROM stations").fetchall()
            latest = conn.execute("""SELECT * FROM (
                SELECT r.*, ROW_NUMBER() OVER(PARTITION BY station_id,fuel ORDER BY submitted_at DESC,report_id DESC) AS rn
                FROM reports r) WHERE rn=1""").fetchall()
            return source["source"], stations, latest

    def submit(self, station, owner, key, fuel, milli, observed, now):
        body = json.dumps([fuel, milli, observed], separators=(",", ":"))
        instant = stamp(now)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM idempotency WHERE expires_at<=?", (instant,))
            old = conn.execute("SELECT * FROM idempotency WHERE owner=? AND station_id=? AND key=?",
                               (owner, station, key)).fetchone()
            if old:
                if old["body"] != body:
                    raise FileExistsError("Idempotency key conflicts with previous submission")
                return conn.execute("SELECT * FROM reports WHERE report_id=?", (old["report_id"],)).fetchone()
            if observed:
                observed_time = datetime.fromisoformat(observed.replace("Z", "+00:00"))
                if not now-timedelta(days=7) <= observed_time <= now+timedelta(minutes=5):
                    raise ValueError("Observation time outside permitted window")
            row = conn.execute("SELECT fuels FROM stations WHERE station_id=?", (station,)).fetchone()
            if row is None:
                raise KeyError(station)
            fuels = json.loads(row["fuels"])
            if fuels and fuel not in fuels:
                raise ValueError("Fuel is not catalogued at this station")
            report_id = str(uuid4())
            conn.execute("INSERT INTO reports VALUES(?,?,?,?,?,?,?)",
                         (report_id,station,fuel,milli,observed,instant,owner))
            conn.execute("INSERT INTO idempotency VALUES(?,?,?,?,?,?)",
                         (owner,station,key,body,report_id,stamp(now+timedelta(hours=24))))
            return conn.execute("SELECT * FROM reports WHERE report_id=?", (report_id,)).fetchone()
