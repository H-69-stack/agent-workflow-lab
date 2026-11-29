"""Persistence.

SQLite in WAL mode, one file, no ORM.  Two reasons this is not negotiable:

1. An experiment record is the *evidence* for a paper.  It has to survive a process
   restart, be queryable by id, and never be silently rewritten.
2. The v3 plan requires every record to carry ``git_sha``/``seed``/``llm``/registry
   snapshot.  Those are cheap to store and impossible to reconstruct later.

Connections are opened per call.  SQLite handles this fine at our write volume (thousands
of rows, not millions) and it removes the whole class of "which thread owns this handle"
bugs that a long-lived connection invites inside a web server.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL,
    status        TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    config        TEXT NOT NULL,
    summary       TEXT,
    error         TEXT
);

CREATE TABLE IF NOT EXISTS candidates (
    candidate_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    task_id      TEXT NOT NULL,
    fingerprint  TEXT NOT NULL,
    strategy     TEXT NOT NULL,
    payload      TEXT NOT NULL,
    PRIMARY KEY (experiment_id, candidate_id)
);

CREATE TABLE IF NOT EXISTS observations (
    observation_id TEXT PRIMARY KEY,
    experiment_id  TEXT NOT NULL,
    candidate_id   TEXT NOT NULL,
    task_id        TEXT NOT NULL,
    level_id       TEXT NOT NULL,
    fidelity_rank  INTEGER NOT NULL,
    round_index    INTEGER NOT NULL DEFAULT 0,
    raw_utility    REAL NOT NULL,
    label_outcome  TEXT,
    coverage       REAL NOT NULL,
    counts         TEXT NOT NULL,
    wall_seconds   REAL NOT NULL,
    payload        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS obs_by_exp ON observations(experiment_id);
CREATE INDEX IF NOT EXISTS obs_by_cand ON observations(experiment_id, candidate_id, level_id);

CREATE TABLE IF NOT EXISTS events (
    experiment_id TEXT NOT NULL,
    seq           INTEGER NOT NULL,
    type          TEXT NOT NULL,
    payload       TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (experiment_id, seq)
);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id   TEXT PRIMARY KEY,
    experiment_id TEXT,
    candidate_id  TEXT,
    created_at    TEXT NOT NULL,
    payload       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at   TEXT NOT NULL,
    method       TEXT NOT NULL,
    path         TEXT NOT NULL,
    client_ip    TEXT,
    auth         TEXT NOT NULL,
    outcome      TEXT NOT NULL,
    detail       TEXT
);
CREATE INDEX IF NOT EXISTS audit_by_time ON audit_log(created_at);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self):
        # A generous timeout: two writers (runner thread + HTTP handler) can collide, and
        # waiting 5s is always better than surfacing "database is locked" to the user.
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------------ experiments

    def create_experiment(self, *, name: str, kind: str, config: Dict[str, Any]) -> str:
        experiment_id = new_id(kind)
        now = _now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO experiments (experiment_id, name, kind, status, created_at, updated_at, config)"
                " VALUES (?, ?, ?, 'queued', ?, ?, ?)",
                (experiment_id, name, kind, now, now, json.dumps(config, ensure_ascii=False)),
            )
        return experiment_id

    def set_status(self, experiment_id: str, status: str, *, summary: Any = None, error: str = None) -> None:
        sets = ["status = ?", "updated_at = ?"]
        args: List[Any] = [status, _now()]
        if summary is not None:
            sets.append("summary = ?")
            args.append(json.dumps(summary, ensure_ascii=False))
        if error is not None:
            sets.append("error = ?")
            args.append(error)
        args.append(experiment_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE experiments SET {', '.join(sets)} WHERE experiment_id = ?", args)

    def get_experiment(self, experiment_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM experiments WHERE experiment_id = ?", (experiment_id,)).fetchone()
        return self._experiment_row(row) if row else None

    def list_experiments(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM experiments ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._experiment_row(r) for r in rows]

    @staticmethod
    def _experiment_row(row: sqlite3.Row) -> Dict[str, Any]:
        out = dict(row)
        out["config"] = json.loads(out["config"])
        out["summary"] = json.loads(out["summary"]) if out["summary"] else None
        return out

    # ------------------------------------------------------------------ candidates

    def add_candidates(self, experiment_id: str, candidates: Iterable[Any]) -> None:
        rows = [
            (
                c.candidate_id,
                experiment_id,
                c.task_id,
                c.fingerprint,
                c.strategy,
                json.dumps(c.to_dict(), ensure_ascii=False),
            )
            for c in candidates
        ]
        if not rows:
            return
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO candidates (candidate_id, experiment_id, task_id, fingerprint, strategy, payload)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )

    def list_candidates(self, experiment_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM candidates WHERE experiment_id = ? ORDER BY rowid", (experiment_id,)
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def get_candidate(self, experiment_id: str, candidate_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM candidates WHERE experiment_id = ? AND candidate_id = ?",
                (experiment_id, candidate_id),
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    # ------------------------------------------------------------------ observations

    def add_observation(
        self,
        *,
        experiment_id: str,
        candidate_id: str,
        task_id: str,
        level_id: str,
        fidelity_rank: int,
        round_index: int,
        observation: Dict[str, Any],
        label_outcome: Optional[str],
    ) -> str:
        observation_id = new_id("obs")
        evaluation = observation["evaluation"]
        payload = dict(observation)
        payload["task_id"] = task_id
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO observations (observation_id, experiment_id, candidate_id, task_id, level_id,"
                " fidelity_rank, round_index, raw_utility, label_outcome, coverage, counts, wall_seconds, payload)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    observation_id,
                    experiment_id,
                    candidate_id,
                    task_id,
                    level_id,
                    fidelity_rank,
                    round_index,
                    float(evaluation["raw_utility"]),
                    label_outcome,
                    float(evaluation["coverage"]),
                    json.dumps(evaluation["counts"]),
                    float(observation["wall_seconds"]),
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
        return observation_id

    def list_observations(
        self, experiment_id: str, *, candidate_id: str = None, level_id: str = None
    ) -> List[Dict[str, Any]]:
        sql = "SELECT payload, label_outcome, task_id, candidate_id, level_id FROM observations WHERE experiment_id = ?"
        args: List[Any] = [experiment_id]
        if candidate_id:
            sql += " AND candidate_id = ?"
            args.append(candidate_id)
        if level_id:
            sql += " AND level_id = ?"
            args.append(level_id)
        sql += " ORDER BY rowid"
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        out = []
        for row in rows:
            item = json.loads(row["payload"])
            item["label_outcome"] = row["label_outcome"]
            out.append(item)
        return out

    # ------------------------------------------------------------------ events

    def append_event(self, experiment_id: str, event_type: str, payload: Dict[str, Any]) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS seq FROM events WHERE experiment_id = ?", (experiment_id,)
            ).fetchone()
            seq = int(row["seq"]) + 1
            conn.execute(
                "INSERT INTO events (experiment_id, seq, type, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                (experiment_id, seq, event_type, json.dumps(payload, ensure_ascii=False), _now()),
            )
        return seq

    def list_events(self, experiment_id: str, *, after: int = 0, limit: int = 5000) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seq, type, payload, created_at FROM events WHERE experiment_id = ? AND seq > ?"
                " ORDER BY seq LIMIT ?",
                (experiment_id, after, limit),
            ).fetchall()
        return [
            {
                "seq": r["seq"],
                "type": r["type"],
                "payload": json.loads(r["payload"]),
                # `at` predates the detail timeline and is what the SSE frames carry;
                # `created_at` is the same instant under the name the views read.
                "at": r["created_at"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    # ------------------------------------------------------------------ artifacts

    def add_artifact(self, payload: Dict[str, Any], *, experiment_id: str = None, candidate_id: str = None) -> str:
        artifact_id = payload.get("artifact_id") or new_id("art")
        payload = dict(payload)
        payload["artifact_id"] = artifact_id
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO artifacts (artifact_id, experiment_id, candidate_id, created_at, payload)"
                " VALUES (?, ?, ?, ?, ?)",
                (artifact_id, experiment_id, candidate_id, payload.get("created_at") or _now(),
                 json.dumps(payload, ensure_ascii=False)),
            )
        return artifact_id

    def list_artifacts(self, *, experiment_id: str = None, limit: int = 100) -> List[Dict[str, Any]]:
        sql = "SELECT payload FROM artifacts"
        args: List[Any] = []
        if experiment_id:
            sql += " WHERE experiment_id = ?"
            args.append(experiment_id)
        sql += " ORDER BY rowid DESC LIMIT ?"
        args.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def get_artifact(self, artifact_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM artifacts WHERE artifact_id = ?", (artifact_id,)
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    def delete_artifact(self, artifact_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM artifacts WHERE artifact_id = ?", (artifact_id,))
        return cursor.rowcount > 0

    # ------------------------------------------------------------------ audit

    def append_audit(
        self,
        *,
        method: str,
        path: str,
        client_ip: Optional[str],
        auth: str,
        outcome: str,
        detail: str = None,
    ) -> int:
        """One audit row.  ``outcome`` is ``ok``/``denied``/``rate_limited``/``error``."""
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO audit_log (created_at, method, path, client_ip, auth, outcome, detail)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (_now(), method, path, client_ip, auth, outcome, detail),
            )
        return int(cursor.lastrowid)

    def list_audit(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY seq DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def prune_events(self, experiment_id: str, *, keep: int = 20000) -> int:
        """Drop the oldest events of one experiment, keeping the newest ``keep``.

        Events are an append-only journal, but an unbounded journal is a disk-exhaustion
        bug (the main system produced multi-GB logs this way).  The newest ``keep`` rows
        are the ones a replay UI needs; older rows are summarised into the experiment
        summary by the time a run is that long.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT seq FROM events WHERE experiment_id = ? ORDER BY seq DESC LIMIT 1 OFFSET ?",
                (experiment_id, keep),
            ).fetchone()
            if row is None:
                return 0
            cutoff = int(row["seq"])
            cursor = conn.execute(
                "DELETE FROM events WHERE experiment_id = ? AND seq <= ?", (experiment_id, cutoff)
            )
        return cursor.rowcount
