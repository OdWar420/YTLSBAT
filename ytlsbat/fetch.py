"""Fetch video metadata and chat with yt-dlp.

Raw chat is cached per video in the cache directory (``YTLSBAT_CACHE`` or the platform
cache dir), so re-analysing a stream never downloads it again.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

import pandas as pd
from yt_dlp import YoutubeDL

from .parse import parse_live_chat_json

META_FIELDS = (
    'id', 'title', 'uploader', 'uploader_id', 'uploader_url', 'channel_id', 'channel_url',
    'view_count', 'concurrent_view_count', 'like_count', 'duration', 'live_status', 'was_live',
    'upload_date', 'release_timestamp', 'webpage_url', 'categories', 'tags', 'thumbnail',
)

_VIDEO_ID = re.compile(r'(?:v=|/live/|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})')


def cache_dir() -> Path:
    env = os.environ.get('YTLSBAT_CACHE')
    if env:
        base = Path(env)
    elif os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'ytlsbat' / 'cache'
    else:
        base = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'ytlsbat'
    base.mkdir(parents=True, exist_ok=True)
    return base


def video_id_from_url(url: str) -> str | None:
    """Best-effort video ID from a URL or bare ID (None for channel/@handle URLs)."""
    if re.fullmatch(r'[A-Za-z0-9_-]{11}', url):
        return url
    m = _VIDEO_ID.search(url)
    return m.group(1) if m else None


def _ydl(opts: dict) -> YoutubeDL:
    base = {'quiet': True, 'no_warnings': True, 'noprogress': True}
    base.update(opts)
    return YoutubeDL(base)


def fetch_video_metadata(url: str, prefer_cache: bool = False) -> dict:
    """Video metadata via yt-dlp. With prefer_cache, reuse meta.json saved next to a cached chat."""
    vid = video_id_from_url(url)
    if prefer_cache and vid:
        mp = cache_dir() / vid / 'meta.json'
        if mp.exists() and (cache_dir() / vid / 'live_chat.json').exists():
            meta = json.loads(mp.read_text(encoding='utf-8'))
            meta['has_chat_replay'] = True
            return meta
    with _ydl({'skip_download': True}) as ydl:
        info = ydl.extract_info(url, download=False)
    meta = {k: info.get(k) for k in META_FIELDS}
    meta['has_chat_replay'] = 'live_chat' in (info.get('subtitles') or {})
    return meta


def cached_chat_path(video_id: str) -> Path:
    return cache_dir() / video_id / 'live_chat.json'


def download_chat_replay(url: str, meta: dict | None = None, refresh: bool = False) -> Path:
    """Download (or reuse the cached) chat replay; return the path to live_chat.json."""
    if meta is not None and meta.get('live_status') in ('is_live', 'is_upcoming'):
        raise RuntimeError(
            f"stream is {meta['live_status']}; the chat replay only exists after the stream has ended "
            "(use `ytlsbat check` for live streams)")
    vid = (meta or {}).get('id') or video_id_from_url(url)
    if vid:
        target = cached_chat_path(vid)
        if target.exists() and not refresh:
            return target
    with tempfile.TemporaryDirectory(prefix='ytlsbat_') as tmp:
        opts = {
            'skip_download': True,
            'writesubtitles': True,
            'subtitleslangs': ['live_chat'],
            'outtmpl': os.path.join(tmp, '%(id)s.%(ext)s'),
        }
        with _ydl(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        if 'live_chat' not in (info.get('subtitles') or {}):
            raise RuntimeError('video does not have a chat replay')
        files = [f for f in os.listdir(tmp) if f.endswith('.live_chat.json')]
        if not files:
            raise RuntimeError('yt-dlp did not produce a live_chat.json file')
        target = cached_chat_path(info['id'])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(os.path.join(tmp, files[0]), target)
        (target.parent / 'meta.json').write_text(
            json.dumps({k: info.get(k) for k in META_FIELDS}, ensure_ascii=False, default=str), encoding='utf-8')
    return target


def fetch_chat_replay(url: str, meta: dict | None = None, refresh: bool = False) -> pd.DataFrame:
    """Chat replay as a DataFrame; timestamp = seconds since the stream started."""
    return parse_live_chat_json(str(download_chat_replay(url, meta, refresh)))
