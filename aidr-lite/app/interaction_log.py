"""SQLite-backed interaction logging for AIDR Lite."""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any


class InteractionLog:
    """Persists guard interactions to a local SQLite database."""

    def __init__(self, db_path: str = "data/interactions.db") -> None:
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._db_path = db_path
        self._init_db()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS interactions (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id      TEXT NOT NULL UNIQUE,
                    timestamp       TEXT NOT NULL,
                    event_type      TEXT NOT NULL,
                    policy          TEXT NOT NULL,
                    blocked         INTEGER NOT NULL DEFAULT 0,
                    transformed     INTEGER NOT NULL DEFAULT 0,
                    latency_ms      REAL NOT NULL,
                    summary         TEXT,
                    input_messages  TEXT,
                    output_messages TEXT,
                    detectors_json  TEXT,
                    app_id          TEXT,
                    user_id         TEXT,
                    llm_provider    TEXT,
                    model           TEXT,
                    source_ip       TEXT
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ts ON interactions(timestamp)"
            )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _json_encode(obj: Any) -> str | None:
        if obj is None:
            return None
        return json.dumps(obj, default=str)

    @staticmethod
    def _json_decode(text: str | None) -> Any:
        if text is None:
            return None
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return text

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def log_event(
        self,
        *,
        request_id: str,
        timestamp: str,
        event_type: str,
        policy: str,
        blocked: bool,
        transformed: bool,
        latency_ms: float,
        summary: str | None = None,
        input_messages: Any = None,
        output_messages: Any = None,
        detectors_json: Any = None,
        app_id: str | None = None,
        user_id: str | None = None,
        llm_provider: str | None = None,
        model: str | None = None,
        source_ip: str | None = None,
    ) -> None:
        """Insert a single interaction row."""
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO interactions (
                    request_id, timestamp, event_type, policy,
                    blocked, transformed, latency_ms, summary,
                    input_messages, output_messages, detectors_json,
                    app_id, user_id, llm_provider, model, source_ip
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    request_id,
                    timestamp,
                    event_type,
                    policy,
                    int(blocked),
                    int(transformed),
                    latency_ms,
                    summary,
                    self._json_encode(input_messages),
                    self._json_encode(output_messages),
                    self._json_encode(detectors_json),
                    app_id,
                    user_id,
                    llm_provider,
                    model,
                    source_ip,
                ),
            )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get_recent(self, limit: int = 50) -> list[dict]:
        """Return the most recent *limit* interactions as dicts."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM interactions ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()

        results: list[dict] = []
        for row in rows:
            d = dict(row)
            d["input_messages"] = self._json_decode(d.get("input_messages"))
            d["output_messages"] = self._json_decode(d.get("output_messages"))
            d["detectors_json"] = self._json_decode(d.get("detectors_json"))
            d["blocked"] = bool(d.get("blocked"))
            d["transformed"] = bool(d.get("transformed"))
            results.append(d)
        return results

    def get_stats(self) -> dict:
        """Return aggregate statistics across all logged interactions."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT
                    COUNT(*)               AS total,
                    SUM(blocked)           AS blocked,
                    SUM(transformed)       AS transformed,
                    SUM(CASE WHEN blocked = 0 AND transformed = 0 THEN 1 ELSE 0 END) AS clean,
                    AVG(latency_ms)        AS avg_latency_ms
                FROM interactions"""
            ).fetchone()

            stats = {
                "total": row["total"] or 0,
                "blocked": row["blocked"] or 0,
                "transformed": row["transformed"] or 0,
                "clean": row["clean"] or 0,
                "avg_latency_ms": round(row["avg_latency_ms"] or 0, 2),
            }

            # Per-detector breakdown
            detector_rows = conn.execute(
                "SELECT detectors_json FROM interactions WHERE detectors_json IS NOT NULL"
            ).fetchall()

        detector_counts: dict[str, int] = {}
        for dr in detector_rows:
            parsed = self._json_decode(dr["detectors_json"])
            if isinstance(parsed, dict):
                for det_name, det_info in parsed.items():
                    if isinstance(det_info, dict) and det_info.get("detected"):
                        detector_counts[det_name] = (
                            detector_counts.get(det_name, 0) + 1
                        )

        stats["detector_counts"] = detector_counts
        return stats
