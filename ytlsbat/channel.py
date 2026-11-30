"""Channel audit: the same replay analysis over a channel's recent streams, as a trend."""
from __future__ import annotations

import re
import time

import pandas as pd

from .coord import coordination_summary
from .signals import authors_stats, stream_summary

TREND_COLUMNS = ['date', 'video_id', 'title', 'views', 'duration_min', 'messages', 'viewer_chatters',
                 'chatters_per_1000_views', 'bot_like_share', 'copy_bursts', 'staff_messages']


def channel_streams_url(channel: str) -> str:
    """'@handle', a channel URL or a channel ID -> its /streams tab."""
    c = channel.strip()
    if c.startswith('http'):
        c = re.sub(r'/(streams|videos|featured|live)/?$', '', c.rstrip('/'))
        return c + '/streams'
    if c.startswith('UC') and len(c) == 24:
        return f'https://www.youtube.com/channel/{c}/streams'
    return f"https://www.youtube.com/{c if c.startswith('@') else '@' + c}/streams"


def list_past_streams(channel: str, last: int = 10) -> list[dict]:
    from yt_dlp import YoutubeDL
    opts = {'quiet': True, 'no_warnings': True, 'extract_flat': True, 'playlistend': last * 2 + 5}
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(channel_streams_url(channel), download=False)
    out = []
    for e in info.get('entries') or []:
        if e.get('live_status') in ('is_live', 'is_upcoming', 'post_live'):
            continue
        out.append({'id': e.get('id'), 'title': e.get('title')})
        if len(out) >= last:
            break
    return out


def audit_stream(url: str, save: bool = True, refresh: bool = False) -> dict:
    """Replay audit of one stream -> one trend row (and stored in the local database)."""
    from .fetch import fetch_chat_replay, fetch_video_metadata
    from .store import save_audit
    meta = fetch_video_metadata(url)
    chat = fetch_chat_replay(url, meta, refresh=refresh)
    from .score import explain_scores
    auth = explain_scores(authors_stats(chat), chat)
    summ = stream_summary(chat, auth)
    coord = coordination_summary(chat, auth)['counts']
    views = meta.get('view_count') or 0
    date = meta.get('upload_date') or ''
    row = {
        'date': f'{date[:4]}-{date[4:6]}-{date[6:]}' if len(date) == 8 else date,
        'video_id': meta.get('id'), 'title': meta.get('title'), 'views': views,
        'duration_min': round((meta.get('duration') or 0) / 60),
        'messages': summ.get('messages', 0), 'viewer_chatters': summ.get('viewer_authors', 0),
        'chatters_per_1000_views': round(summ.get('viewer_authors', 0) / views * 1000, 2) if views else None,
        'bot_like_share': round(summ.get('bot_like_share_of_viewer_msgs', 0.0), 3),
        'copy_bursts': coord['copy_bursts'], 'staff_messages': summ.get('staff_messages', 0),
    }
    if save:
        save_audit(meta, auth, {**summ, **coord, 'views': views})
    return row


def audit_channel(channel: str, last: int = 10, progress=print) -> pd.DataFrame:
    streams = list_past_streams(channel, last)
    progress(f'[channel] {len(streams)} past streams found')
    rows = []
    for i, s in enumerate(streams, 1):
        url = f"https://www.youtube.com/watch?v={s['id']}"
        t = time.time()
        try:
            rows.append(audit_stream(url))
            r = rows[-1]
            progress(f"[channel] {i}/{len(streams)} {r['date']}  {r['messages']:>6} msgs  "
                     f"{r['chatters_per_1000_views']} chatters/1k views  ({time.time() - t:.0f} s)")
        except Exception as e:
            progress(f"[channel] {i}/{len(streams)} skipped {s['id']}: {e}")
    return pd.DataFrame(rows, columns=TREND_COLUMNS).sort_values('date').reset_index(drop=True)
