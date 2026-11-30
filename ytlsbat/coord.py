"""Coordinated behaviour: accounts that act as a group.

Single accounts can look human; farms give themselves away together:

* **copy bursts** - the same (or near-same) message from several accounts within seconds;
* **synchronised presence** - accounts that start and stop chatting in the same minutes;
* **name families** - handles built from one template (``@name-x7k2``, ``@name-p9q4`` ...).

Short hype chants ("W", "1", "gg") are ignored for copy bursts: real audiences spam those too.
"""
from __future__ import annotations

import re

import pandas as pd

from .signals import STAFF_CLASSES, is_known_chat_bot, normalize_text

BURST_COLUMNS = ['text', 'accounts', 'messages', 'start_s', 'span_s']
PRESENCE_COLUMNS = ['first_minute', 'last_minute', 'accounts', 'messages', 'examples']
FAMILY_COLUMNS = ['pattern', 'accounts', 'messages', 'examples']


def _viewer_chat(chat: pd.DataFrame, auth: pd.DataFrame | None) -> pd.DataFrame:
    c = chat[chat['author'] != ''].copy()
    if auth is not None and not auth.empty and 'author_class' in auth.columns:
        staff = set(auth.loc[auth['author_class'].isin(STAFF_CLASSES), 'author'])
        c = c[~c['author'].isin(staff)]
    for col in ('is_moderator', 'is_owner'):
        if col in c.columns:  # missing badge info (NaN) means "no badge", not True
            c = c[~c[col].fillna(False).astype(bool)]
    return c[~c['author'].map(is_known_chat_bot)]


def _token_key(msg: str) -> str:
    """Order-insensitive key so 'great stream bro' and 'bro great stream' match."""
    words = sorted(set(re.findall(r'\w+', str(msg).casefold())))
    return ' '.join(words)


def copy_bursts(chat: pd.DataFrame, auth: pd.DataFrame | None = None, window_s: float = 20,
                min_accounts: int = 4, min_key_len: int = 6, with_authors: bool = False) -> pd.DataFrame:
    """Same/near-same message from >= min_accounts distinct viewer accounts within window_s seconds."""
    c = _viewer_chat(chat, auth)
    if c.empty:
        return pd.DataFrame(columns=BURST_COLUMNS)
    c['_k'] = c['message'].map(normalize_text)
    c['_t'] = c['message'].map(_token_key)
    out = []
    for keycol in ('_k', '_t'):
        for key, g in c[c[keycol].str.len() >= min_key_len].groupby(keycol):
            if g['author'].nunique() < min_accounts:
                continue
            g = g.sort_values('timestamp')
            ts, authors = g['timestamp'].tolist(), g['author'].tolist()
            i = 0
            for j in range(len(ts)):
                while ts[j] - ts[i] > window_s:
                    i += 1
                win_auth = set(authors[i:j + 1])
                if len(win_auth) >= min_accounts:
                    # extend the burst as far as the window keeps sliding
                    k = j
                    while k + 1 < len(ts) and ts[k + 1] - ts[k] <= window_s:
                        k += 1
                    seg = g.iloc[i:k + 1]
                    out.append({'text': seg['message'].iloc[0][:80], 'accounts': seg['author'].nunique(),
                                'messages': len(seg), 'start_s': round(float(seg['timestamp'].min()), 1),
                                'span_s': round(float(seg['timestamp'].max() - seg['timestamp'].min()), 1),
                                'member_set': frozenset(seg['author'])})
                    break
    cols = BURST_COLUMNS + (['member_set'] if with_authors else [])
    if not out:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(out).sort_values(['accounts', 'messages'], ascending=False)
    # The two key passes and overlapping windows often find the same burst: keep the biggest one.
    kept = []
    for r in df.itertuples():
        key, a, b = normalize_text(r.text), r.start_s, r.start_s + r.span_s
        if any(k[0] == key and a <= k[2] and b >= k[1] for k in kept):
            continue
        kept.append((key, a, b, r.Index))
    return df.loc[[k[3] for k in kept], cols].reset_index(drop=True)


def burst_participation(chat: pd.DataFrame, auth: pd.DataFrame | None = None) -> dict[str, tuple[int, int]]:
    """author -> (number of copy bursts joined, largest burst size)."""
    out: dict[str, tuple[int, int]] = {}
    b = copy_bursts(chat, auth, with_authors=True)
    for r in b.itertuples():
        for a in r.member_set:
            n, big = out.get(a, (0, 0))
            out[a] = (n + 1, max(big, int(r.accounts)))
    return out


def synchronized_presence(chat: pd.DataFrame, auth: pd.DataFrame | None = None, min_accounts: int = 5,
                          min_messages: int = 3, min_span_min: int = 3) -> pd.DataFrame:
    """Groups of >= min_accounts viewer accounts whose first AND last message fall in the same minutes."""
    c = _viewer_chat(chat, auth)
    if c.empty:
        return pd.DataFrame(columns=PRESENCE_COLUMNS)
    per = c.groupby('author').agg(first=('timestamp', 'min'), last=('timestamp', 'max'), messages=('timestamp', 'size'))
    per = per[per['messages'] >= min_messages]
    per['first_minute'] = (per['first'] // 60).astype(int)
    per['last_minute'] = (per['last'] // 60).astype(int)
    # Short visits (and everyone arriving at the start) are too common to mean anything.
    per = per[per['last_minute'] - per['first_minute'] >= min_span_min]
    rows = []
    for (f, l), g in per.groupby(['first_minute', 'last_minute']):
        if len(g) >= min_accounts:
            rows.append({'first_minute': int(f), 'last_minute': int(l), 'accounts': len(g),
                         'messages': int(g['messages'].sum()), 'examples': ', '.join(list(g.index[:4]))})
    return pd.DataFrame(rows, columns=PRESENCE_COLUMNS).sort_values('accounts', ascending=False).reset_index(drop=True)


def _shape(handle: str) -> str | None:
    """Template of a handle: letters stay, a random-looking suffix becomes its character classes.
    '@kai-x7k2' -> '@kai-<a9a9>', '@user-qz8rk2' -> '@user-<aa9aa9>'; plain names -> None."""
    h = str(handle)
    m = re.match(r'^(@?[A-Za-z]+[-_.]?)([A-Za-z0-9]{3,})$', h)
    if not m or not re.search(r'\d', m.group(2)):
        return None
    suffix = re.sub(r'[A-Za-z]', 'a', re.sub(r'\d', '9', m.group(2)))
    return f'{m.group(1).lower()}<{suffix}>'


def name_families(auth: pd.DataFrame, min_accounts: int = 4) -> pd.DataFrame:
    """Viewer handles that share one template (same stem + same random-suffix shape)."""
    if auth is None or auth.empty:
        return pd.DataFrame(columns=FAMILY_COLUMNS)
    a = auth[auth.get('author_class', pd.Series('viewer', index=auth.index)).eq('viewer')].copy()
    a['_shape'] = a['author'].map(_shape)
    rows = []
    for shape, g in a.dropna(subset=['_shape']).groupby('_shape'):
        if len(g) >= min_accounts:
            rows.append({'pattern': shape, 'accounts': len(g), 'messages': int(g['messages'].sum()),
                         'examples': ', '.join(g['author'].head(4))})
    return pd.DataFrame(rows, columns=FAMILY_COLUMNS).sort_values('accounts', ascending=False).reset_index(drop=True)


def coordination_summary(chat: pd.DataFrame, auth: pd.DataFrame) -> dict:
    bursts = copy_bursts(chat, auth)
    presence = synchronized_presence(chat, auth)
    families = name_families(auth)
    return {
        'copy_bursts': bursts, 'synchronized_presence': presence, 'name_families': families,
        'counts': {'copy_bursts': int(len(bursts)), 'accounts_in_copy_bursts': int(bursts['accounts'].sum()) if len(bursts) else 0,
                   'presence_groups': int(len(presence)), 'name_families': int(len(families))},
    }
