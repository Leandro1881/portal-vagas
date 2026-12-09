"""Histórico em SQLite: status nova / vista / expirada."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .normalize import SCHEMA

JSON_COLS = {"regioes_aceitas", "stack_tags", "trilhas", "score_detalhe"}
EXTRA = ["trilhas", "score", "score_detalhe", "expired_at", "expired_reason", "url_checked_at"]
COLS = SCHEMA + EXTRA

DDL = f"""
CREATE TABLE IF NOT EXISTS jobs (
  {", ".join(f"{c} {'TEXT PRIMARY KEY' if c == 'id' else ('REAL' if c in ('salary_min', 'salary_max') else ('INTEGER' if c in ('is_remote', 'score') else 'TEXT'))}" for c in COLS)}
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS ix_jobs_source ON jobs(source);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT, report TEXT);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    db.executescript(DDL)
    return db


def _enc(col, v):
    if col in JSON_COLS and v is not None:
        return json.dumps(v, ensure_ascii=False)
    if col == "is_remote" and v is not None:
        return int(bool(v))
    return v


def row_to_job(r: sqlite3.Row) -> dict:
    d = dict(r)
    for c in JSON_COLS:
        if d.get(c):
            d[c] = json.loads(d[c])
    if d.get("is_remote") is not None:
        d["is_remote"] = bool(d["is_remote"])
    return d


def upsert(db: sqlite3.Connection, jobs: list[dict], now: str) -> dict:
    stats = {"novas": 0, "vistas": 0, "reativadas": 0}
    for j in jobs:
        cur = db.execute("SELECT status, first_seen_at FROM jobs WHERE id=?", (j["id"],)).fetchone()
        row = {c: _enc(c, j.get(c)) for c in COLS}
        row["last_seen_at"] = now
        row["expired_at"] = None
        row["expired_reason"] = None
        if cur is None:
            row["first_seen_at"] = now
            row["status"] = "nova"
            stats["novas"] += 1
            db.execute(f"INSERT INTO jobs ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})",
                       [row[c] for c in COLS])
        else:
            row["first_seen_at"] = cur["first_seen_at"]
            row["status"] = "vista"
            stats["reativadas" if cur["status"] == "expirada" else "vistas"] += 1
            sets = [c for c in COLS if c not in ("id", "url_checked_at")]
            db.execute(f"UPDATE jobs SET {', '.join(f'{c}=?' for c in sets)} WHERE id=?",
                       [row[c] for c in sets] + [j["id"]])
    db.commit()
    return stats


def expire_missing(db: sqlite3.Connection, ok_sources: list[str], seen_ids: set[str], now: str) -> int:
    """Vaga que sumiu de uma fonte que respondeu OK nesta execução vira 'expirada'."""
    if not ok_sources:
        return 0
    q = f"SELECT id FROM jobs WHERE status!='expirada' AND source IN ({','.join('?' * len(ok_sources))})"
    gone = [r["id"] for r in db.execute(q, ok_sources) if r["id"] not in seen_ids]
    db.executemany("UPDATE jobs SET status='expirada', expired_at=?, expired_reason='sumiu da fonte' WHERE id=?",
                   [(now, i) for i in gone])
    db.commit()
    return len(gone)


def hide_filtered(db: sqlite3.Connection, ids: set[str]) -> int:
    """Vaga ainda na fonte, mas que não passa mais no filtro de título (ex.: config mudou): sai do site, sem expirar."""
    if not ids:
        return 0
    ids = list(ids)
    n = 0
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        n += db.execute(f"UPDATE jobs SET trilhas='[]' WHERE id IN ({','.join('?' * len(chunk))})", chunk).rowcount
    db.commit()
    return n


def check_urls(db: sqlite3.Connection, client, now: str, max_n: int, days_between: int) -> dict:
    """Checa 404/410 nas vagas ativas que estão há mais tempo sem checagem."""
    limit = (datetime.fromisoformat(now) - timedelta(days=days_between)).isoformat(timespec="seconds")
    rows = db.execute("""SELECT id, url FROM jobs WHERE status!='expirada' AND url IS NOT NULL
                         AND trilhas IS NOT NULL AND trilhas!='[]'
                         AND (url_checked_at IS NULL OR url_checked_at < ?)
                         ORDER BY url_checked_at IS NOT NULL, url_checked_at LIMIT ?""", (limit, max_n)).fetchall()
    res = {"checadas": 0, "expiradas": 0, "erros": 0, "bloqueadas_robots": 0}
    for r in rows:
        try:
            st = client.status_of(r["url"])
        except Exception:
            res["erros"] += 1
            continue
        if st is None:
            res["bloqueadas_robots"] += 1
            db.execute("UPDATE jobs SET url_checked_at=? WHERE id=?", (now, r["id"]))
            continue
        res["checadas"] += 1
        if st in (404, 410):
            res["expiradas"] += 1
            db.execute("UPDATE jobs SET status='expirada', expired_at=?, expired_reason=?, url_checked_at=? WHERE id=?",
                       (now, f"URL {st}", now, r["id"]))
        else:
            db.execute("UPDATE jobs SET url_checked_at=? WHERE id=?", (now, r["id"]))
    db.commit()
    return res


def jobs_for_site(db: sqlite3.Connection, now: str, days_expired: int) -> list[dict]:
    limit = (datetime.fromisoformat(now) - timedelta(days=days_expired)).isoformat(timespec="seconds")
    rows = db.execute("""SELECT * FROM jobs WHERE trilhas IS NOT NULL AND trilhas!='[]'
                         AND (status!='expirada' OR expired_at >= ?)""", (limit,)).fetchall()
    return [row_to_job(r) for r in rows]


def save_run(db: sqlite3.Connection, started: str, finished: str, report: dict):
    db.execute("INSERT INTO runs (started_at, finished_at, report) VALUES (?,?,?)",
               (started, finished, json.dumps(report, ensure_ascii=False)))
    db.commit()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
