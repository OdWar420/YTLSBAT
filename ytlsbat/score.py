"""Bot-likeness scoring.

`explain_scores` (0-100 with reasons) is the v2 score used everywhere. `bot_like_score` /
`bot_scores` are the original 0-10 heuristic, kept for authors.csv files from YTLSBAT v1.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def bot_like_score(row: pd.Series) -> float:
    msgs = row.get('messages', 0) or 0
    rep = row.get('repetition_ratio', 0.0) or 0.0
    avg_len = row.get('avg_len', 0.0) or 0.0
    avg_gap = row.get('avg_gap_s', np.nan)
    s = 0.0
    s += min(msgs / 50.0, 2.0)
    s += rep * 3.0
    s += (1.0 if avg_len <= 8 else 0.0)
    if not np.isnan(avg_gap):
        s += (1.0 if avg_gap < 12 else 0.0)
    return float(s)


def bot_scores(auth: pd.DataFrame) -> pd.Series:
    """Vectorised bot_like_score for a whole authors table (same formula)."""
    n = len(auth)
    def col(name, default):
        return pd.to_numeric(auth[name], errors='coerce') if name in auth.columns else pd.Series([default] * n, index=auth.index, dtype=float)
    msgs = col('messages', 0.0).fillna(0.0)
    rep = col('repetition_ratio', 0.0).fillna(0.0)
    avg_len = col('avg_len', 0.0).fillna(0.0)
    gap = col('avg_gap_s', np.nan)
    s = np.minimum(msgs / 50.0, 2.0) + rep * 3.0 + (avg_len <= 8).astype(float) + (gap.notna() & (gap < 12)).astype(float)
    return s.astype(float)


# --------------------------------------------------------------------------- v2: explained 0-100 score

SCORE_THRESHOLD = 50  # accounts at or above this are counted as "bot-like"


def _num(row, key, default=np.nan):
    v = row.get(key, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v


def explain_account(row) -> tuple[int, list[str]]:
    """Suspicion score 0-100 for one author row, with the reasons that produced it.

    Points (capped at 100): repetition up to 30, short messages 15, fast cadence 10, clockwork
    timing 15, low variety 10, volume up to 10, copy bursts 25-35, default avatar 5,
    auto-generated name 5, new account 10. Members, verified channels and old accounts get
    points taken off.
    """
    n = _num(row, 'messages', 0)
    pts, why = 0.0, []

    rep = _num(row, 'near_dup_ratio', _num(row, 'repetition_ratio', 0))
    if n >= 3 and rep >= 0.3:
        p = min(rep, 1.0) * 30
        pts += p; why.append(f'{rep * 100:.0f} % of messages repeat')
    avg_len = _num(row, 'avg_len', np.nan)
    if not np.isnan(avg_len) and n >= 3 and avg_len <= 8:
        pts += 15 if avg_len <= 4 else 10; why.append(f'messages average {avg_len:.1f} characters')
    gap = _num(row, 'avg_gap_s')
    if not np.isnan(gap) and n >= 3 and gap < 12:
        pts += 10; why.append(f'a message every {gap:.1f} s on average')
    cv = _num(row, 'gap_cv')
    if not np.isnan(cv) and n >= 5 and cv < 0.35:
        pts += 15; why.append(f'very regular timing (variation {cv:.2f})')
    ent = _num(row, 'msg_entropy')
    if not np.isnan(ent) and n >= 5 and ent < 2.0:
        pts += 10; why.append(f'tiny vocabulary (entropy {abs(ent):.1f})')
    if n >= 20:
        p = min(n / 100, 1.0) * 10
        pts += p; why.append(f'{int(n)} messages')
    bursts = int(_num(row, 'copy_bursts', 0) or 0)
    if bursts:
        pts += min(35, 25 + 5 * (bursts - 1))
        why.append(f"posted the same line as {int(_num(row, 'copy_burst_size', 0)) - 1}+ other accounts within seconds"
                   + (f' ({bursts}×)' if bursts > 1 else ''))
    if bool(row.get('default_avatar', False)) and pts > 0:
        pts += 5; why.append('default avatar')
    if bool(row.get('autogen_handle', False)) and pts > 0:
        pts += 5; why.append('auto-generated name')
    age = _num(row, 'account_age_days')
    if not np.isnan(age):
        if age < 30:
            pts += 10; why.append(f'account {int(age)} days old')
        elif age > 3 * 365:
            pts -= 10; why.append(f'account {age / 365:.0f} years old (−)')
    if bool(row.get('is_member', False)):
        pts -= 20; why.append('channel member (−)')
    if bool(row.get('is_verified', False)):
        pts -= 30; why.append('verified channel (−)')
    return int(round(max(0.0, min(100.0, pts)))), why


def explain_scores(auth: pd.DataFrame, chat: pd.DataFrame | None = None) -> pd.DataFrame:
    """Add 'suspicion' (0-100) and 'reasons' columns to an authors table.

    Pass the chat as well to include coordination: accounts that join copy bursts (the same line
    from several accounts within seconds) get points, because farm accounts often look normal alone.
    """
    out = auth.copy()
    if chat is not None and not chat.empty and not out.empty:
        from .coord import burst_participation
        part = burst_participation(chat, out)
        out['copy_bursts'] = out['author'].map(lambda a: part.get(a, (0, 0))[0])
        out['copy_burst_size'] = out['author'].map(lambda a: part.get(a, (0, 0))[1])
    res = [explain_account(r) for r in out.to_dict('records')]
    out['suspicion'] = [r[0] for r in res]
    out['reasons'] = ['; '.join(r[1]) for r in res]
    return out
