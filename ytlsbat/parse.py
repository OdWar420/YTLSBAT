"""Parse yt-dlp live_chat JSON (replay or live) into a chat DataFrame."""
from __future__ import annotations

import json
import re
from typing import Iterable

import numpy as np
import pandas as pd


CHAT_COLUMNS = ['timestamp', 'time_text', 'author', 'author_channel_id', 'message', 'type']
# Extra per-message facts YouTube sends with every chat item (v2).
EXTRA_COLUMNS = ['wall_ts', 'is_owner', 'is_moderator', 'is_verified', 'is_member', 'member_months', 'default_avatar']
ALL_COLUMNS = CHAT_COLUMNS + EXTRA_COLUMNS

_MEMBER_MONTHS = re.compile(r'(\d+)\s*(month|year)', re.I)

# YouTube renderer name -> message type (same names chat-downloader used)
RENDERER_TYPES = {
    'liveChatTextMessageRenderer': 'text_message',
    'liveChatPaidMessageRenderer': 'paid_message',
    'liveChatPaidStickerRenderer': 'paid_sticker',
    'liveChatMembershipItemRenderer': 'membership_item',
    'liveChatSponsorshipsGiftPurchaseAnnouncementRenderer': 'membership_gift_purchase',
    'liveChatSponsorshipsGiftRedemptionAnnouncementRenderer': 'membership_gift_redemption',
}


def _runs_to_text(node) -> str:
    """Flatten a YouTube 'runs' / 'simpleText' node; emojis become their shortcut or the emoji itself."""
    if not node:
        return ''
    if 'simpleText' in node:
        return node['simpleText']
    parts = []
    for run in node.get('runs', []):
        if 'text' in run:
            parts.append(run['text'])
        elif 'emoji' in run:
            emoji = run['emoji']
            if emoji.get('isCustomEmoji'):
                shortcuts = emoji.get('shortcuts') or []
                parts.append(shortcuts[0] if shortcuts else '')
            else:
                parts.append(emoji.get('emojiId', ''))
    return ''.join(parts)


def _time_text_to_seconds(text: str):
    """'-9:27' -> -567.0, '1:02:03' -> 3723.0; None if unparseable."""
    if not text:
        return None
    neg = text.startswith('-')
    try:
        parts = [int(p) for p in text.lstrip('-').split(':')]
    except ValueError:
        return None
    secs = 0
    for p in parts:
        secs = secs * 60 + p
    return float(-secs if neg else secs)


def _unwrap_renderer(item: dict):
    """Return (renderer_name, renderer_dict) for a chat item, unwrapping gift-purchase headers."""
    for name, rend in item.items():
        if name == 'liveChatSponsorshipsGiftPurchaseAnnouncementRenderer':
            header = (rend.get('header') or {}).get('liveChatSponsorshipsHeaderRenderer', {})
            merged = dict(header)
            merged.setdefault('authorExternalChannelId', rend.get('authorExternalChannelId'))
            merged.setdefault('timestampUsec', rend.get('timestampUsec'))
            merged['message'] = header.get('primaryText')
            return name, merged
        return name, rend
    return None, None


def _badges(rend: dict) -> dict:
    """Owner / moderator / verified / member flags and membership length from authorBadges."""
    out = {'is_owner': False, 'is_moderator': False, 'is_verified': False, 'is_member': False, 'member_months': 0}
    for b in rend.get('authorBadges') or []:
        r = b.get('liveChatAuthorBadgeRenderer') or {}
        icon = (r.get('icon') or {}).get('iconType', '')
        tip = r.get('tooltip') or ''
        if icon == 'OWNER':
            out['is_owner'] = True
        elif icon == 'MODERATOR':
            out['is_moderator'] = True
        elif icon in ('VERIFIED', 'CHECK_CIRCLE_THICK'):
            out['is_verified'] = True
        elif r.get('customThumbnail') is not None or 'member' in tip.lower():
            out['is_member'] = True
            m = _MEMBER_MONTHS.search(tip)
            if m:
                n = int(m.group(1))
                out['member_months'] = n * 12 if m.group(2).lower().startswith('year') else n
    return out


def _default_avatar(rend: dict) -> bool:
    """YouTube's auto-generated letter avatars are served from /ytc/ paths."""
    thumbs = (rend.get('authorPhoto') or {}).get('thumbnails') or []
    return bool(thumbs) and '/ytc/' in (thumbs[0].get('url') or '')


def parse_live_chat_lines(lines: Iterable[str]) -> pd.DataFrame:
    """Parse yt-dlp live_chat JSON lines (replay or live, complete or partial)."""
    rows = []
    live = False
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:  # e.g. a half-written last line of a live .part file
            continue
        if not isinstance(obj, dict):  # fragment files can hold bare strings/numbers
            continue
        live = live or bool(obj.get('isLive'))
        replay = obj.get('replayChatItemAction', {})
        offset_ms = replay.get('videoOffsetTimeMsec', obj.get('videoOffsetTimeMsec'))
        for action in replay.get('actions', []):
            item = (action.get('addChatItemAction') or {}).get('item')
            if not item:
                continue
            name, rend = _unwrap_renderer(item)
            mtype = RENDERER_TYPES.get(name)
            if mtype is None:  # placeholders, engagement banners, etc.
                continue
            msg = _runs_to_text(rend.get('message'))
            if not msg and mtype == 'membership_item':
                msg = _runs_to_text(rend.get('headerSubtext'))
            if mtype == 'paid_message':
                amount = _runs_to_text(rend.get('purchaseAmountText'))
                msg = f"[{amount}] {msg}".strip()
            time_text = _runs_to_text(rend.get('timestampText'))
            ts = float(offset_ms) / 1000.0 if offset_ms is not None else np.nan
            if time_text.startswith('-'):
                # pre-stream (waiting room) chat: YouTube reports offset 0, use the negative time text
                ts = _time_text_to_seconds(time_text) or ts
            usec = rend.get('timestampUsec')
            wall = int(usec) / 1e6 if usec else np.nan
            b = _badges(rend)
            rows.append((
                ts, time_text, _runs_to_text(rend.get('authorName')), rend.get('authorExternalChannelId') or '',
                msg, mtype, wall, b['is_owner'], b['is_moderator'], b['is_verified'], b['is_member'],
                b['member_months'], _default_avatar(rend),
            ))
    df = pd.DataFrame(rows, columns=ALL_COLUMNS)
    if df.empty:
        return df
    if live:
        # Live chat: video offsets are not meaningful; use wall-clock seconds since the first message.
        df['timestamp'] = df['wall_ts'] - df['wall_ts'].min()
    df['timestamp'] = df['timestamp'].astype(float)
    df['message'] = df['message'].fillna('').astype(str)
    df['author'] = df['author'].fillna('')
    df['author_channel_id'] = df['author_channel_id'].fillna('')
    df.attrs['live'] = live
    return df.sort_values('timestamp', kind='stable').reset_index(drop=True)


def parse_live_chat_json(path: str) -> pd.DataFrame:
    """Parse a yt-dlp *.live_chat.json file (one JSON object per line)."""
    with open(path, encoding='utf-8') as fh:
        return parse_live_chat_lines(fh)
