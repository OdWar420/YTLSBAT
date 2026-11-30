"""Parse yt-dlp live_chat JSON (replay or live) into a chat DataFrame."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd


CHAT_COLUMNS = ['timestamp', 'time_text', 'author', 'author_channel_id', 'message', 'type']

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


def parse_live_chat_json(path: str) -> pd.DataFrame:
    """Parse a yt-dlp *.live_chat.json file (one JSON object per line)."""
    rows = []
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            replay = obj.get('replayChatItemAction', {})
            offset_ms = replay.get('videoOffsetTimeMsec')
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
                rows.append((
                    ts,
                    time_text,
                    _runs_to_text(rend.get('authorName')),
                    rend.get('authorExternalChannelId') or '',
                    msg,
                    mtype,
                ))
    df = pd.DataFrame(rows, columns=CHAT_COLUMNS)
    if df.empty:
        return df
    df['timestamp'] = df['timestamp'].astype(float)
    df['message'] = df['message'].fillna('').astype(str)
    df['author'] = df['author'].fillna('')
    df['author_channel_id'] = df['author_channel_id'].fillna('')
    return df.sort_values('timestamp', kind='stable').reset_index(drop=True)
