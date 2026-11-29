"""Shared Weather persistence for multiple API replicas."""
import json
from datetime import datetime
from threading import Lock

import psycopg

from app.models import iso_z
from app.store import RETENTION


class PostgresStore:
    def __init__(self, url):
        self.url = url
        self.lock = Lock()
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS bundles (
                    kind TEXT NOT NULL CHECK(kind IN ('weather','air')),
                    cell TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    PRIMARY KEY(kind, cell)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS samples (
                    cell TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    at TEXT NOT NULL,
                    value DOUBLE PRECISION NOT NULL,
                    source TEXT NOT NULL,
                    ingested_at TEXT NOT NULL,
                    PRIMARY KEY(cell, metric, at)
                )
            """)

    def connect(self):
        return psycopg.connect(
            self.url, connect_timeout=3,
            options="-c statement_timeout=3000 -c lock_timeout=3000"
        )

    def load_bundles(self):
        with self.connect() as db:
            rows = db.execute(
                "SELECT kind, cell, payload FROM bundles"
            ).fetchall()
        return [(kind, cell, json.loads(payload))
                for kind, cell, payload in rows]

    def save_bundle(self, kind, cell, bundle):
        with self.connect() as db:
            db.execute("""
                INSERT INTO bundles VALUES (%s,%s,%s,%s)
                ON CONFLICT(kind,cell) DO UPDATE
                SET payload=excluded.payload,
                    retrieved_at=excluded.retrieved_at
                WHERE excluded.retrieved_at >= bundles.retrieved_at
            """, (kind, cell, json.dumps(bundle),
                  bundle["retrieved_at"]))

    def save_samples(self, cell, rows, source, ingested_at):
        if not rows:
            return
        stamp = iso_z(ingested_at)
        with self.connect() as db:
            with db.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO samples VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(cell,metric,at) DO UPDATE
                    SET value=excluded.value,
                        source=excluded.source,
                        ingested_at=excluded.ingested_at
                    WHERE excluded.ingested_at >= samples.ingested_at
                """, [(cell, metric, iso_z(at), value, source, stamp)
                      for metric, at, value in rows])
            db.execute(
                "DELETE FROM samples WHERE at < %s",
                (iso_z(ingested_at - RETENTION),)
            )

    def samples(self, cell, metric, start, end):
        with self.connect() as db:
            rows = db.execute("""
                SELECT at,value,source,ingested_at FROM samples
                WHERE cell=%s AND metric=%s AND at >= %s AND at < %s
                ORDER BY at
            """, (cell, metric, iso_z(start), iso_z(end))).fetchall()
            earliest = db.execute(
                "SELECT MIN(at) FROM samples WHERE cell=%s AND metric=%s",
                (cell, metric)
            ).fetchone()[0]
        points = [
            (datetime.fromisoformat(at.replace("Z", "+00:00")), value)
            for at, value, _, _ in rows
        ]
        return (
            points,
            max((row[3] for row in rows), default=None),
            sorted({row[2] for row in rows}),
            datetime.fromisoformat(earliest.replace("Z", "+00:00"))
            if earliest else None,
        )
