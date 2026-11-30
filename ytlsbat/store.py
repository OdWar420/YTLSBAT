"""Local SQLite store of everything YTLSBAT has measured (``<cache dir>/ytlsbat.db``)."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS streams (
    video_id TEXT PRIMARY KEY, title TEXT, channel_id TEXT, uploader TEXT,
    first_seen REAL, last_seen REAL
);
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT NOT NULL, kind TEXT NOT NULL,
    started REAL, ended REAL, metrics TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS samples (
    check_id INTEGER NOT NULL, wall_ts REAL NOT NULL, viewers INTEGER
);
CREATE TABLE IF NOT EXISTS authors_seen (
    author_channel_id TEXT NOT NULL, name TEXT, video_id TEXT NOT NULL, stream_channel_id TEXT,
    messages INTEGER, bot_score REAL, author_class TEXT,
    PRIMARY KEY (author_channel_id, video_id)
);
CREATE INDEX IF NOT EXISTS idx_checks_video ON checks(video_id);
CREATE INDEX IF NOT EXISTS idx_seen_author ON authors_seen(author_channel_id);
CREATE INDEX IF NOT EXISTS idx_samples_check ON samples(check_id);
"""


def db_path() -> Path:
    from .fetch import cache_dir
    return cache_dir() / 'ytlsbat.db'


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(str(path or db_path()))
    con.executescript(SCHEMA)
    return con


def upsert_stream(con: sqlite3.Connection, meta: dict) -> None:
    now = time.time()
    con.execute(
        "INSERT INTO streams(video_id, title, channel_id, uploader, first_seen, last_seen) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(video_id) DO UPDATE SET title=excluded.title, last_seen=excluded.last_seen",
        (meta.get('id'), meta.get('title'), meta.get('channel_id'), meta.get('uploader'), now, now))


def save_live_check(check, path: str | Path | None = None, kind: str = 'live') -> int:
    """Persist a LiveCheck (stream, metrics, viewer samples); returns the check id."""
    with connect(path) as con:
        upsert_stream(con, check.meta)
        cur = con.execute(
            "INSERT INTO checks(video_id, kind, started, ended, metrics, created) VALUES (?,?,?,?,?,?)",
            (check.meta.get('id'), kind, check.meta.get('check_started'), check.meta.get('check_ended'),
             json.dumps(check.metrics, default=str), time.time()))
        cid = cur.lastrowid
        save_authors(con, check.meta.get('id'), check.meta.get('channel_id'), check.authors)
        con.executemany("INSERT INTO samples(check_id, wall_ts, viewers) VALUES (?,?,?)",
                        [(cid, float(r.wall_ts), None if r.viewers is None or r.viewers != r.viewers else int(r.viewers))
                         for r in check.samples.itertuples()])
        return cid


def list_checks(path: str | Path | None = None, limit: int = 20, kind: str | None = None) -> list[dict]:
    where, params = ('WHERE c.kind = ?', [kind]) if kind else ('', [])
    with connect(path) as con:
        rows = con.execute(
            "SELECT c.id, c.video_id, s.title, c.kind, c.started, c.metrics FROM checks c "
            f"LEFT JOIN streams s ON s.video_id = c.video_id {where} ORDER BY c.id DESC LIMIT ?",
            (*params, limit)).fetchall()
    return [{'id': r[0], 'video_id': r[1], 'title': r[2], 'kind': r[3], 'started': r[4],
             'metrics': json.loads(r[5] or '{}')} for r in rows]


def save_authors(con: sqlite3.Connection, video_id: str, stream_channel_id: str | None, auth) -> None:
    """Remember which accounts chatted in which stream (for cross-stream recurrence)."""
    from .score import explain_scores
    if auth is None or auth.empty or not video_id:
        return
    a = auth[auth['author_channel_id'].astype(str) != ''].copy()
    a['bot_score'] = (a if 'suspicion' in a.columns else explain_scores(a))['suspicion']
    con.executemany(
        "INSERT INTO authors_seen VALUES (?,?,?,?,?,?,?) ON CONFLICT(author_channel_id, video_id) DO UPDATE SET "
        "messages=excluded.messages, bot_score=excluded.bot_score, author_class=excluded.author_class, name=excluded.name",
        [(r.author_channel_id, r.author, video_id, stream_channel_id, int(r.messages), float(r.bot_score),
          getattr(r, 'author_class', 'viewer')) for r in a.itertuples()])


def save_audit(meta: dict, auth, metrics: dict, path: str | Path | None = None) -> int | None:
    """Persist a replay audit (stream, summary metrics, authors)."""
    if not meta.get('id'):
        return None
    with connect(path) as con:
        upsert_stream(con, meta)
        cur = con.execute(
            "INSERT INTO checks(video_id, kind, started, ended, metrics, created) VALUES (?,?,?,?,?,?)",
            (meta['id'], 'audit', meta.get('release_timestamp'), None, json.dumps(metrics, default=str), time.time()))
        save_authors(con, meta['id'], meta.get('channel_id'), auth)
        return cur.lastrowid


def recurring_accounts(path: str | Path | None = None, min_streams: int = 3, min_channels: int = 2,
                       limit: int = 100) -> list[dict]:
    """Viewer accounts seen chatting in many stored streams across different channels."""
    with connect(path) as con:
        rows = con.execute(
            "SELECT author_channel_id, MAX(name), COUNT(DISTINCT video_id), COUNT(DISTINCT stream_channel_id), "
            "SUM(messages), AVG(bot_score), GROUP_CONCAT(DISTINCT stream_channel_id) FROM authors_seen "
            "WHERE author_class = 'viewer' GROUP BY author_channel_id "
            "HAVING COUNT(DISTINCT video_id) >= ? AND COUNT(DISTINCT stream_channel_id) >= ? "
            "ORDER BY COUNT(DISTINCT stream_channel_id) DESC, COUNT(DISTINCT video_id) DESC, AVG(bot_score) DESC LIMIT ?",
            (min_streams, min_channels, limit)).fetchall()
    return [{'author_channel_id': r[0], 'name': r[1], 'streams': r[2], 'channels': r[3], 'messages': r[4],
             'avg_bot_score': round(r[5] or 0, 2), 'stream_channels': (r[6] or '').split(',')} for r in rows]
