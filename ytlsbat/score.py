"""Bot-likeness scoring."""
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
