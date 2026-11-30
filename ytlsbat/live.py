"""Live check: sample the viewer count and record the live chat side by side.

The viewer count only exists while a stream is live, so this is the one moment the two
can be compared. yt-dlp provides both without an API key:

* ``concurrent_view_count`` from the watch page, sampled every ``interval`` seconds;
* the live chat, written line by line to ``<id>.live_chat.json.part`` by yt-dlp's
  live-chat downloader, which runs in a subprocess for the length of the check.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .parse import parse_live_chat_json
from .signals import authors_stats, stream_summary

SAMPLE_COLUMNS = ['wall_ts', 'viewers']


@dataclass
class LiveCheck:
    """Result of a live check."""
    meta: dict
    samples: pd.DataFrame            # wall_ts, viewers
    chat: pd.DataFrame               # parsed chat inside the check window
    authors: pd.DataFrame
    minutes: pd.DataFrame            # per-minute viewers / messages / chatters
    metrics: dict = field(default_factory=dict)
    verdict: dict = field(default_factory=dict)


def sample_viewers(url: str, ydl=None) -> tuple[int | None, dict]:
    """One viewer-count sample. Returns (concurrent viewers or None, info subset)."""
    from yt_dlp import YoutubeDL
    own = ydl is None
    ydl = ydl or YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'noprogress': True})
    try:
        info = ydl.extract_info(url, download=False)
    finally:
        if own:
            ydl.close()
    keep = {k: info.get(k) for k in ('id', 'title', 'uploader', 'channel_id', 'live_status', 'categories',
                                     'concurrent_view_count', 'view_count', 'webpage_url')}
    keep['has_live_chat'] = 'live_chat' in (info.get('subtitles') or {})
    return info.get('concurrent_view_count'), keep


def start_chat_recorder(url: str, workdir: Path) -> subprocess.Popen:
    """Start yt-dlp's live-chat downloader in the background (writes <id>.live_chat.json.part)."""
    cmd = [sys.executable, '-m', 'yt_dlp', '--quiet', '--no-warnings', '--skip-download',
           '--write-subs', '--sub-langs', 'live_chat', '-o', str(workdir / '%(id)s.%(ext)s'), url]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=flags)


def stop_chat_recorder(proc: subprocess.Popen, timeout: float = 10) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=timeout)


def find_chat_file(workdir: Path) -> Path | None:
    files = sorted(workdir.glob('*.live_chat.json*'), key=lambda p: p.stat().st_size, reverse=True)
    files = [f for f in files if '-Frag' not in f.name]
    return files[0] if files else None


def _step_jumps(minutes: pd.DataFrame, rel: float = 0.25, abs_min: int = 200) -> list[dict]:
    """Viewer jumps between consecutive minutes that the chat does not follow."""
    out = []
    m = minutes.dropna(subset=['viewers']).reset_index(drop=True)
    for i in range(1, len(m)):
        v0, v1 = m.loc[i - 1, 'viewers'], m.loc[i, 'viewers']
        dv = v1 - v0
        if v0 <= 0 or abs(dv) < abs_min or abs(dv) / v0 < rel:
            continue
        c0, c1 = m.loc[i - 1, 'messages'], m.loc[i, 'messages']
        chat_change = (c1 - c0) / max(c0, 1)
        follows = np.sign(chat_change) == np.sign(dv) and abs(chat_change) >= rel / 2
        out.append({'minute': int(m.loc[i, 'minute']), 'viewers_before': int(v0), 'viewers_after': int(v1),
                    'messages_before': int(c0), 'messages_after': int(c1), 'chat_follows': bool(follows)})
    return out


def _per_minute_ratio(minutes: pd.DataFrame, chat: pd.DataFrame, staff_names: set) -> float | None:
    if minutes.empty or 'viewer_chatters' not in minutes.columns:
        return None
    r = (minutes['viewer_chatters'] / minutes['viewers'] * 1000).replace([np.inf, -np.inf], np.nan).dropna()
    return round(float(r.mean()), 2) if len(r) else None


def live_metrics(chat: pd.DataFrame, samples: pd.DataFrame, t0: float, t1: float,
                 chat_available: bool = True) -> tuple[dict, pd.DataFrame]:
    """Viewer-vs-chat metrics for the window [t0, t1] (wall-clock seconds).

    chat_available=False means the stream has no live chat (disabled or members-only): chat-based
    ratios are then None, never 0, so such streams are not mistaken for silent audiences."""
    s = samples.dropna(subset=['viewers']).sort_values('wall_ts')
    c = chat[(chat['wall_ts'] >= t0) & (chat['wall_ts'] <= t1)].copy() if not chat.empty else chat.copy()
    duration_min = max((t1 - t0) / 60.0, 1e-9)

    auth = authors_stats(c) if not c.empty else pd.DataFrame()
    staff_names = set(auth.loc[auth['author_class'] != 'viewer', 'author']) if not auth.empty else set()

    n_min = max(1, int(np.ceil(duration_min)))
    if n_min > 1 and (t1 - t0) - 60 * (n_min - 1) < 30:  # drop a trailing stub shorter than 30 s
        n_min -= 1
    rows = []
    for k in range(n_min):
        a, b = t0 + 60 * k, (t0 + 60 * (k + 1)) if k < n_min - 1 else t1
        win = c[(c['wall_ts'] >= a) & (c['wall_ts'] < b)] if not c.empty else c
        sv = s[(s['wall_ts'] >= a) & (s['wall_ts'] < b)]['viewers']
        if sv.empty and not s.empty:  # nearest sample
            sv = s.iloc[[int((s['wall_ts'] - (a + b) / 2).abs().argmin())]]['viewers']
        viewers = float(sv.mean()) if not sv.empty else np.nan
        chatters = int(win['author'].nunique()) if not win.empty else 0
        vchat = int(win.loc[~win['author'].isin(staff_names), 'author'].nunique()) if not win.empty else 0
        rows.append({'minute': k, 'viewers': viewers, 'messages': int(len(win)), 'chatters': chatters,
                     'viewer_chatters': vchat,
                     'chatters_per_1000': (vchat / viewers * 1000) if viewers and viewers > 0 else np.nan})
    minutes = pd.DataFrame(rows)

    avg_v = float(s['viewers'].mean()) if not s.empty else np.nan
    uniq = int(c['author'].nunique()) if not c.empty else 0
    summ = stream_summary(c, auth) if not c.empty else {}
    viewer_chatters = len(set(c['author']) - staff_names) if not c.empty else 0
    metrics = {
        'duration_min': round(duration_min, 1),
        'samples': int(len(s)),
        'avg_viewers': round(avg_v) if not np.isnan(avg_v) else None,
        'min_viewers': int(s['viewers'].min()) if not s.empty else None,
        'max_viewers': int(s['viewers'].max()) if not s.empty else None,
        'messages': int(len(c)),
        'messages_per_min': round(len(c) / duration_min, 1),
        'unique_chatters': uniq,
        'viewer_chatters': viewer_chatters,
        # Length-independent: average over the minutes of (different viewers chatting that minute / viewers).
        # Unique chatters over the whole window grow with the length of the check, so they are kept
        # only as 'window_chatters_per_1000_viewers' for information.
        'chatters_per_1000_viewers': _per_minute_ratio(minutes, c, staff_names),
        'window_chatters_per_1000_viewers': round(viewer_chatters / avg_v * 1000, 2) if avg_v and avg_v > 0 else None,
        'messages_per_min_per_1000_viewers': round(len(c) / duration_min / avg_v * 1000, 2) if avg_v and avg_v > 0 else None,
        'bot_like_share_of_viewer_msgs': round(summ.get('bot_like_share_of_viewer_msgs', 0.0), 3),
        'staff_messages': summ.get('staff_messages', 0),
        'viewer_jumps': _step_jumps(minutes),
    }
    metrics['unmatched_jumps'] = sum(1 for j in metrics['viewer_jumps'] if not j['chat_follows'])
    metrics['chat_available'] = bool(chat_available)
    if not chat_available:
        for k in ('chatters_per_1000_viewers', 'messages_per_min_per_1000_viewers', 'bot_like_share_of_viewer_msgs'):
            metrics[k] = None
        metrics['unmatched_jumps'] = 0
    return metrics, minutes


def run_check(url: str, minutes: float = 15, interval: float = 60, workdir: str | Path = 'out',
              sampler: Callable[[str], tuple[int | None, dict]] | None = None,
              recorder_start: Callable[[str, Path], subprocess.Popen] | None = None,
              sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time,
              progress: Callable[[str], None] = print) -> LiveCheck:
    """Sample viewers every `interval` s for `minutes` while recording the live chat."""
    from yt_dlp import YoutubeDL
    workdir = Path(workdir)
    chatdir = workdir / 'live_chat'
    chatdir.mkdir(parents=True, exist_ok=True)

    ydl = None
    if sampler is None:
        ydl = YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'noprogress': True})
        sampler = lambda u: sample_viewers(u, ydl)  # noqa: E731
    viewers, meta = sampler(url)
    if meta.get('live_status') != 'is_live':
        raise RuntimeError(f"stream is not live (live_status={meta.get('live_status')}); "
                           "for a finished stream use `ytlsbat audit`")
    proc = (recorder_start or start_chat_recorder)(meta.get('webpage_url') or url, chatdir)
    t0 = clock()
    samples = [(t0, viewers)]
    progress(f'[live] {meta.get("title")!s:.70}')
    progress(f'[live] sampling viewers every {interval:g} s for {minutes:g} min (chat recorded in the background)')
    progress(f'[live] 0:00  viewers {viewers if viewers is not None else "?":>8}')
    try:
        end = t0 + minutes * 60
        while True:
            now = clock()
            if now >= end:
                break
            sleep(min(interval, end - now))
            if clock() >= end:
                break
            v, m = sampler(url)
            samples.append((clock(), v))
            if m.get('live_status') not in (None, 'is_live'):
                progress('[live] stream ended, stopping early')
                break
            el = int(clock() - t0)
            progress(f'[live] {el // 60}:{el % 60:02d}  viewers {v if v is not None else "?":>8}')
    finally:
        stop_chat_recorder(proc)
        if ydl is not None:
            ydl.close()
    t1 = clock()

    path = find_chat_file(chatdir)
    chat = parse_live_chat_json(str(path)) if path else pd.DataFrame(columns=['wall_ts', 'author', 'message'])
    sdf = pd.DataFrame(samples, columns=SAMPLE_COLUMNS)
    chat_available = path is not None and meta.get('has_live_chat', True) is not False
    if not chat_available:
        progress('[live] this stream has no live chat (disabled or members-only)')
    metrics, per_min = live_metrics(chat, sdf, t0, t1, chat_available=chat_available)
    win = chat[(chat['wall_ts'] >= t0) & (chat['wall_ts'] <= t1)] if not chat.empty else chat
    meta = dict(meta, check_started=t0, check_ended=t1)
    return LiveCheck(meta=meta, samples=sdf, chat=win.reset_index(drop=True),
                     authors=authors_stats(win) if not win.empty else pd.DataFrame(),
                     minutes=per_min, metrics=metrics)
