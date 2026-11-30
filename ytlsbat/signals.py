"""Per-minute and per-author chat signals."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

import numpy as np
import pandas as pd


def gini_coefficient(x: np.ndarray) -> float:
    if len(x) == 0:
        return 0.0
    x = x.astype(float)
    if np.amin(x) < 0:
        x -= np.amin(x)
    mean_x = np.mean(x)
    if mean_x == 0:
        return 0.0
    diff_sum = np.abs(np.subtract.outer(x, x)).mean()
    return diff_sum / (2 * mean_x)


def shannon_entropy(tokens) -> float:
    if not tokens:
        return 0.0
    from collections import Counter
    counts = Counter(tokens)
    total = sum(counts.values())
    probs = [c / total for c in counts.values()]
    return -sum(p * math.log2(p) for p in probs if p > 0)


def minute_bins(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=['minute','messages','unique_authors','duplicates_ratio'])
    df = df.copy()
    df['minute'] = (df['timestamp'] // 60).astype(int)
    grp = df.groupby('minute')
    return pd.DataFrame({
        'minute': grp.size().index,
        'messages': grp.size().values,
        'unique_authors': grp['author'].nunique().values,
        'duplicates_ratio': grp['message'].apply(lambda s: 1 - s.nunique() / max(len(s),1)).values,
    })


# Third-party chat bots that channels run themselves; they are automated by design, not fake viewers.
KNOWN_CHAT_BOTS = {
    'streamelements', 'nightbot', 'moobot', 'fossabot', 'streamlabs', 'wizebot', 'botrix',
    'restream', 'streamerbot', 'sery_bot', 'kofistreambot', 'pretzelrocks',
}

AUTHOR_COLUMNS = [
    'author', 'author_channel_id', 'messages', 'avg_gap_s', 'repetition_ratio', 'msg_entropy', 'avg_len',
    'gap_cv', 'burstiness', 'near_dup_ratio', 'emoji_only_ratio', 'is_owner', 'is_moderator', 'is_verified',
    'is_member', 'member_months', 'default_avatar', 'autogen_handle', 'author_class',
]

_AUTOGEN = re.compile(r'^@?user-[a-z0-9]{6,}$', re.I)
_NON_WORD = re.compile(r'[\W_]+', re.UNICODE)
_REPEATS = re.compile(r'(.)\1+')


def normalize_text(msg: str) -> str:
    """Comparison key for near-duplicates: casefold, strip punctuation/spaces, collapse repeated
    characters. 'W!!  WWWW', 'w w' and 'W' all become 'w'. Only used for equality, never shown."""
    t = unicodedata.normalize('NFKC', str(msg)).casefold()
    t = _NON_WORD.sub('', t)
    return _REPEATS.sub(r'\1', t)


def is_emoji_only(msg: str) -> bool:
    m = str(msg).strip()
    if not m:
        return False
    if re.fullmatch(r'(:[\w-]+:\s*)+', m):  # custom emoji shortcuts
        return True
    return all(unicodedata.category(c) in ('So', 'Sk', 'Mn', 'Cf', 'Zs') or c in '\u200d\ufe0f' for c in m)


def is_known_chat_bot(name: str) -> bool:
    return normalize_text(str(name).lstrip('@')) in {normalize_text(b) for b in KNOWN_CHAT_BOTS}


def author_class(row) -> str:
    """owner | moderator | known_bot | viewer. The first three are 'channel staff'."""
    if row.get('is_owner'):
        return 'owner'
    if is_known_chat_bot(row.get('author', '')):
        return 'known_bot'
    if row.get('is_moderator'):
        return 'moderator'
    return 'viewer'


STAFF_CLASSES = ('owner', 'moderator', 'known_bot')


def authors_stats(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=AUTHOR_COLUMNS)
    df = df[df['author'] != ''].copy()
    if 'author_channel_id' not in df.columns:
        df['author_channel_id'] = ''
    if 'timestamp' not in df.columns:
        df['timestamp'] = df['wall_ts'] - df['wall_ts'].min() if 'wall_ts' in df.columns else 0.0
    for c, default in (('is_owner', False), ('is_moderator', False), ('is_verified', False),
                       ('is_member', False), ('member_months', 0), ('default_avatar', False)):
        if c not in df.columns:
            df[c] = default
    df['_norm'] = df['message'].map(normalize_text)
    df['_emoji'] = df['message'].map(is_emoji_only)

    def metrics(sub):
        sub = sub.sort_values('timestamp')
        n = len(sub)
        gaps = np.diff(sub['timestamp'].values.astype(float))
        if len(gaps):
            mu, sd = float(np.mean(gaps)), float(np.std(gaps))
            avg_gap = mu
            gap_cv = sd / mu if mu > 0 else np.nan
            burst = (sd - mu) / (sd + mu) if (sd + mu) > 0 else np.nan
        else:
            avg_gap = gap_cv = burst = np.nan
        rep = 1 - sub['message'].nunique() / n
        near = 1 - sub['_norm'].nunique() / n
        tokens = ' '.join(sub['message'].tolist()).split()
        return pd.Series({
            'messages': n, 'avg_gap_s': avg_gap, 'repetition_ratio': rep,
            'msg_entropy': shannon_entropy(tokens), 'avg_len': float(sub['message'].str.len().mean()),
            'gap_cv': gap_cv, 'burstiness': burst, 'near_dup_ratio': near,
            'emoji_only_ratio': float(sub['_emoji'].mean()),
            'is_owner': bool(sub['is_owner'].any()), 'is_moderator': bool(sub['is_moderator'].any()),
            'is_verified': bool(sub['is_verified'].any()), 'is_member': bool(sub['is_member'].any()),
            'member_months': int(pd.to_numeric(sub['member_months'], errors='coerce').fillna(0).max()),
            'default_avatar': bool(sub['default_avatar'].any()),
        })

    cols = ['timestamp', 'message', '_norm', '_emoji', 'is_owner', 'is_moderator', 'is_verified',
            'is_member', 'member_months', 'default_avatar']
    out = (df.groupby(['author', 'author_channel_id'], dropna=False)[cols]
             .apply(metrics).reset_index())
    out['autogen_handle'] = out['author'].astype(str).str.match(_AUTOGEN)
    out['author_class'] = out.apply(author_class, axis=1)
    return out[AUTHOR_COLUMNS]


def stream_summary(df_chat: pd.DataFrame, auth: pd.DataFrame, bot_threshold: float | None = None) -> dict:
    """Stream-level chat facts. Channel staff (owner, moderators, known chat bots) are counted separately
    and excluded from the bot-like share, because they are automated or privileged by design."""
    from .score import SCORE_THRESHOLD, explain_scores
    if df_chat.empty or auth.empty:
        return {'messages': 0, 'authors': 0}
    bot_threshold = SCORE_THRESHOLD if bot_threshold is None else bot_threshold
    a = auth if 'suspicion' in auth.columns else explain_scores(auth, df_chat)
    staff = a['author_class'].isin(STAFF_CLASSES) if 'author_class' in a.columns else pd.Series(False, index=a.index)
    viewers = a[~staff]
    flagged = viewers[viewers['suspicion'] >= bot_threshold]
    total = int(a['messages'].sum())
    viewer_msgs = int(viewers['messages'].sum())
    return {
        'messages': total,
        'authors': int(len(a)),
        'staff_authors': int(staff.sum()),
        'staff_messages': int(a.loc[staff, 'messages'].sum()),
        'viewer_authors': int(len(viewers)),
        'viewer_messages': viewer_msgs,
        'bot_like_authors': int(len(flagged)),
        'bot_like_messages': int(flagged['messages'].sum()),
        'bot_like_share_of_viewer_msgs': (float(flagged['messages'].sum()) / viewer_msgs) if viewer_msgs else 0.0,
        'one_message_authors': int((viewers['messages'] == 1).sum()),
        'default_avatar_share': float(viewers['default_avatar'].mean()) if 'default_avatar' in viewers and len(viewers) else 0.0,
    }


def top_repeated_phrases(df: pd.DataFrame, min_len: int = 6, top_k: int = 25) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=['phrase','count'])
    texts = [m.strip() for m in df['message'].tolist() if len(m.strip()) >= min_len]
    from collections import Counter
    items = Counter(texts).most_common(top_k)
    return pd.DataFrame(items, columns=['phrase','count'])


def creation_clusters(auth: pd.DataFrame, window_days: int = 7, min_size: int = 5) -> pd.DataFrame:
    """Groups of viewer accounts created within `window_days` of each other (needs API enrichment).

    Returns one row per cluster: start date, end date, accounts, messages. Organic audiences are
    spread over years; many chatters created in the same week is a classic sign of bulk-made accounts.
    """
    cols = ['start', 'end', 'accounts', 'messages']
    if 'account_created' not in auth.columns:
        return pd.DataFrame(columns=cols)
    a = auth[auth.get('author_class', 'viewer') == 'viewer'].copy() if 'author_class' in auth.columns else auth.copy()
    a['created'] = pd.to_datetime(a['account_created'], errors='coerce')
    a = a.dropna(subset=['created']).sort_values('created')
    if a.empty:
        return pd.DataFrame(columns=cols)
    out, start = [], 0
    dates = a['created'].tolist()
    for i in range(1, len(dates) + 1):
        if i == len(dates) or (dates[i] - dates[start]).days > window_days:
            grp = a.iloc[start:i]
            if len(grp) >= min_size:
                out.append({'start': grp['created'].min().date(), 'end': grp['created'].max().date(),
                            'accounts': len(grp), 'messages': int(grp['messages'].sum())})
            start = i
    return pd.DataFrame(out, columns=cols)
