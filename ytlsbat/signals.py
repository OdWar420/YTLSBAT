"""Per-minute and per-author chat signals."""
from __future__ import annotations

import math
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


def authors_stats(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=['author','author_channel_id','messages','avg_gap_s','repetition_ratio','msg_entropy','avg_len'])
    df = df[df['author'] != '']
    def metrics(sub):
        sub = sub.sort_values('timestamp')
        gaps = np.diff(sub['timestamp'].values)
        avg_gap = float(np.mean(gaps)) if len(gaps) else np.nan
        rep = 1 - sub['message'].nunique() / len(sub) if len(sub) else 0.0
        tokens = ' '.join(sub['message'].tolist()).split()
        ent = shannon_entropy(tokens)
        avg_len = float(np.mean([len(m) for m in sub['message'].tolist()])) if len(sub) else 0.0
        return pd.Series({'messages': len(sub), 'avg_gap_s': avg_gap, 'repetition_ratio': rep, 'msg_entropy': ent, 'avg_len': avg_len})
    return (
        df.groupby(['author','author_channel_id'], dropna=False)[['timestamp', 'message']]
          .apply(metrics)
          .reset_index()
    )


def top_repeated_phrases(df: pd.DataFrame, min_len: int = 6, top_k: int = 25) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=['phrase','count'])
    texts = [m.strip() for m in df['message'].tolist() if len(m.strip()) >= min_len]
    from collections import Counter
    items = Counter(texts).most_common(top_k)
    return pd.DataFrame(items, columns=['phrase','count'])
