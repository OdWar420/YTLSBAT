"""Baseline: how much do comparable live streams chat?

A live check's "chatters per 1,000 viewers" only means something next to other streams of the
same kind and size. The baseline is a set of measured live checks, grouped by category and
viewer-count bucket. YTLSBAT ships an aggregate baseline (quantiles only, no stream names or IDs)
in ``ytlsbat/data/baseline.json``; checks you collect yourself are added on top from the local store.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib import resources
from pathlib import Path

import numpy as np

BUCKETS = [(0, 1_000, '<1k'), (1_000, 5_000, '1k-5k'), (5_000, 20_000, '5k-20k'), (20_000, float('inf'), '20k+')]
METRICS = ('chatters_per_1000_viewers', 'messages_per_min_per_1000_viewers', 'bot_like_share_of_viewer_msgs')
QUANTILES = tuple(round(i * 0.05, 2) for i in range(21))  # q00, q05, ..., q100
SEARCH_URL = 'https://www.youtube.com/results?search_query={q}&sp=EgJAAQ%3D%3D'  # YouTube's "Live" filter
DEFAULT_QUERIES = ('gaming', 'live gameplay', 'esports', 'just chatting', 'music live', 'podcast live',
                   'sports live', 'news live', 'irl stream', 'minecraft', 'fortnite', 'gta', 'valorant')


def bucket(viewers: float | None) -> str | None:
    if viewers is None or viewers != viewers:
        return None
    for lo, hi, name in BUCKETS:
        if lo <= viewers < hi:
            return name
    return None


def category_of(meta: dict) -> str:
    """Coarse category: Gaming, Music, or Other (from yt-dlp's 'categories')."""
    cats = [c.lower() for c in (meta.get('categories') or [])]
    if any('gaming' in c for c in cats):
        return 'Gaming'
    if any('music' in c for c in cats):
        return 'Music'
    return 'Other'


# --------------------------------------------------------------------------- finding streams

def find_live_streams(queries=DEFAULT_QUERIES, per_query: int = 20, min_viewers: int = 50) -> list[dict]:
    """Currently live streams from YouTube search with the Live filter (id, viewers, title)."""
    from yt_dlp import YoutubeDL
    seen, out = set(), []
    with YoutubeDL({'quiet': True, 'no_warnings': True, 'extract_flat': True, 'playlistend': per_query}) as ydl:
        for q in queries:
            try:
                res = ydl.extract_info(SEARCH_URL.format(q=q.replace(' ', '+')), download=False)
            except Exception:
                continue
            for e in res.get('entries') or []:
                vid = e.get('id')
                v = e.get('concurrent_view_count') or e.get('view_count')
                if not vid or vid in seen or e.get('live_status') not in (None, 'is_live') or (v or 0) < min_viewers:
                    continue
                seen.add(vid)
                out.append({'id': vid, 'viewers': v, 'title': e.get('title'), 'query': q})
    return out


def pick_spread(streams: list[dict], n: int) -> list[dict]:
    """Pick up to n streams spread over the viewer buckets (round-robin, largest first per bucket)."""
    by = {name: sorted([s for s in streams if bucket(s['viewers']) == name], key=lambda s: -s['viewers'])
          for _, _, name in BUCKETS}
    out = []
    while len(out) < n and any(by.values()):
        for name in [b[2] for b in BUCKETS]:
            if by[name] and len(out) < n:
                out.append(by[name].pop(0))
    return out


# --------------------------------------------------------------------------- collecting

def collect(n: int = 20, minutes: float = 5, parallel: int = 6, queries=DEFAULT_QUERIES,
            workdir: str | Path = 'baseline_runs', progress=print, db=None) -> list[dict]:
    """Run live checks on n currently live streams (spread over sizes) and store them as baseline."""
    from .live import run_check
    from .store import list_checks, save_live_check
    already = {r['video_id'] for r in list_checks(db, limit=100_000, kind='baseline')}
    streams = pick_spread([s for s in find_live_streams(queries) if s['id'] not in already], n)
    progress(f'[baseline] {len(streams)} live streams picked, {minutes:g} min each, {parallel} at a time')
    results = []

    def one(s):
        url = f"https://www.youtube.com/watch?v={s['id']}"
        chk = run_check(url, minutes=minutes, workdir=Path(workdir) / s['id'], progress=lambda _m: None)
        chk.metrics['category'] = category_of(chk.meta)
        chk.metrics['bucket'] = bucket(chk.metrics.get('avg_viewers'))
        save_live_check(chk, db, kind='baseline')
        return chk

    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futs = {pool.submit(one, s): s for s in streams}
        for f in as_completed(futs):
            s = futs[f]
            try:
                chk = f.result()
                m = chk.metrics
                results.append(m)
                progress(f"[baseline] {m['category']:<6} {m.get('avg_viewers') or 0:>7,} viewers  "
                         f"{m.get('chatters_per_1000_viewers')} chatters/1k")
            except Exception as e:  # stream ended, private, ...
                progress(f"[baseline] skipped {s['id']}: {e}")
    return results


# --------------------------------------------------------------------------- aggregate / load

def _summarise(values: list[float]) -> dict:
    v = np.array([x for x in values if x is not None and x == x], dtype=float)
    if v.size == 0:
        return {'n': 0}
    return {'n': int(v.size), **{f'q{int(round(q * 100)):02d}': round(float(np.quantile(v, q)), 3) for q in QUANTILES}}


def aggregate(metric_rows: list[dict]) -> dict:
    """Quantiles per (category, bucket), per category, and overall. No names or IDs."""
    groups: dict[str, list[dict]] = {}
    metric_rows = [m for m in metric_rows if m.get('chat_available', True) and m.get('chatters_per_1000_viewers') is not None]
    for m in metric_rows:
        cat, b = m.get('category') or 'Other', m.get('bucket') or bucket(m.get('avg_viewers'))
        if not b:
            continue
        for key in (f'{cat}|{b}', f'{cat}|*', f'*|{b}', '*|*'):
            groups.setdefault(key, []).append(m)
    return {
        'created': time.strftime('%Y-%m-%d'),
        'buckets': [b[2] for b in BUCKETS],
        'groups': {k: {met: _summarise([r.get(met) for r in rows]) for met in METRICS} for k, rows in sorted(groups.items())},
        'models': fit_models(metric_rows),
        'n_checks': len(metric_rows),
    }


MODEL_EPS = 0.1      # added before taking logs, so streams with 0 chatters stay on the scale
MODEL_MIN_N = 8


def fit_models(rows: list[dict]) -> dict:
    """Per category (and '*' for all): log10(chatters ratio + eps) ~ a + b * log10(viewers).

    Comparing against this curve instead of coarse size buckets means an inflated viewer count
    cannot hide by moving the stream into a bigger bucket. Only aggregates are stored: the line and
    the quantiles of how far real streams sit from it."""
    out = {}
    cats = sorted({r.get('category') or 'Other' for r in rows}) + ['*']
    for cat in cats:
        sub = [r for r in rows if (cat == '*' or (r.get('category') or 'Other') == cat)
               and r.get('avg_viewers') and r.get('chatters_per_1000_viewers') is not None]
        if len(sub) < MODEL_MIN_N:
            continue
        x = np.log10([r['avg_viewers'] for r in sub])
        y = np.log10([r['chatters_per_1000_viewers'] + MODEL_EPS for r in sub])
        if np.std(x) < 0.05:
            b, a = 0.0, float(np.mean(y))
        else:
            b, a = (float(v) for v in np.polyfit(x, y, 1))
        res = y - (a + b * x)
        out[cat] = {'a': round(a, 5), 'b': round(b, 5), 'eps': MODEL_EPS, 'residuals': _summarise(list(res))}
    return out


def expected_ratio(model: dict, viewers: float) -> float:
    return max(0.0, 10 ** (model['a'] + model['b'] * np.log10(viewers)) - model['eps'])


def shipped_baseline() -> dict:
    try:
        return json.loads(resources.files('ytlsbat').joinpath('data/baseline.json').read_text(encoding='utf-8'))
    except (FileNotFoundError, ModuleNotFoundError):
        return {'groups': {}, 'n_checks': 0}


def local_baseline_rows(db=None) -> list[dict]:
    from .store import list_checks
    return [r['metrics'] for r in list_checks(db, limit=100_000, kind='baseline')]


def load_baseline(db=None) -> dict:
    """Local baseline checks if there are enough (>= 20), else the shipped aggregate."""
    rows = local_baseline_rows(db)
    if len(rows) >= 20:
        agg = aggregate(rows)
        agg['source'] = f'local ({len(rows)} checks)'
        return agg
    base = shipped_baseline()
    base['source'] = f"shipped ({base.get('n_checks', 0)} checks, {base.get('created', '?')})"
    return base


# --------------------------------------------------------------------------- verdict

def _percentile(value: float, q: dict) -> float | None:
    """Share of baseline streams with a LOWER value, from stored quantiles (q00..q100).

    Ties count half (mid-rank): if 15 % of comparable streams also have 0 chatters, a stream with 0
    sits at about the 7th percentile, not at the bottom.
    """
    if not q or q.get('n', 0) == 0 or value is None:
        return None
    pts = sorted((int(k[1:]) / 100, v) for k, v in q.items() if k[0] == 'q' and k[1:].isdigit())
    if not pts:
        return None
    ps = np.array([p for p, _ in pts])
    xs = np.array([v for _, v in pts], dtype=float)
    eq = np.isclose(xs, value, rtol=0, atol=1e-9)
    if eq.any():
        lo, hi = ps[eq].min(), ps[eq].max()
        if lo == ps[0] and len(ps) > 1 and xs[0] == value:
            lo = 0.0  # value equals the minimum: the tie block starts at 0
        return float((lo + hi) / 2)
    if value < xs[0]:
        return 0.0
    if value > xs[-1]:
        return 1.0
    return float(np.interp(value, xs, ps))


def compare(metrics: dict, category: str, base: dict | None = None, min_n: int = 5) -> dict:
    """Place a live check in the baseline and phrase the result in plain sentences."""
    base = base or load_baseline()
    if metrics.get('chat_available') is False:
        return {'level': 'unknown', 'baseline_source': base.get('source'),
                'sentences': ['This stream has no live chat (disabled or members-only), so its viewers cannot be '
                              'compared with chat activity.']}
    b = bucket(metrics.get('avg_viewers'))
    groups = base.get('groups', {})
    # Category first: background music chats far less than gaming at any size.
    for key, label in ((f'{category}|{b}', f'{category} streams with {b} viewers'),
                       (f'{category}|*', f'{category} streams of all sizes'),
                       (f'*|{b}', f'streams with {b} viewers'),
                       ('*|*', 'all measured streams')):
        g = groups.get(key)
        if g and g['chatters_per_1000_viewers'].get('n', 0) >= min_n:
            break
    else:
        return {'level': 'unknown', 'sentences': ['Not enough baseline data to compare this stream yet.'],
                'baseline_source': base.get('source')}

    cq = g['chatters_per_1000_viewers']
    val = metrics.get('chatters_per_1000_viewers')
    models = base.get('models') or {}
    model_key = category if category in models else ('*' if '*' in models else None)
    sentences = []
    if model_key and val is not None and metrics.get('avg_viewers'):
        mdl = models[model_key]
        z = np.log10(val + mdl['eps']) - (mdl['a'] + mdl['b'] * np.log10(metrics['avg_viewers']))
        p = _percentile(float(z), mdl['residuals'])
        exp = expected_ratio(mdl, metrics['avg_viewers'])
        n_model = mdl['residuals']['n']
        level = 'unknown' if p is None else ('far_below' if p <= 0.05 else 'below' if p <= 0.20 else 'normal')
        who = f'{model_key} streams' if model_key != '*' else 'streams'
        if p is not None:
            if p < 0.5:
                rel = {'far_below': 'far below what is typical', 'below': 'below what is typical',
                       'normal': 'a little below typical, but within the normal range'}[level]
                where = f'only about {p * 100:.0f} % of measured streams sit further below their typical value'
            else:
                rel = 'at or above what is typical'
                where = f'more chat than about {p * 100:.0f} % of measured streams, relative to their size'
            sentences.append(
                f"{val} chatters per minute per 1,000 viewers. {who.capitalize()} with about "
                f"{metrics['avg_viewers']:,.0f} viewers typically have {exp:.1f}, so this is {rel}: {where} "
                f"(baseline: {n_model} streams).")
        label = f'{who} (curve)' if p is not None else label
    else:
        p = _percentile(val, cq)
        n_model = cq['n']
        level = 'unknown' if p is None else ('far_below' if p <= 0.05 else 'below' if p <= 0.20 else 'normal')
        if p is not None:
            rel = {'far_below': 'far below', 'below': 'below', 'normal': 'within the normal range of'}[level]
            sentences.append(
                f"{val} chatters per minute per 1,000 viewers is {rel} comparable streams: the median for {label} is "
                f"{cq['q50']}, and about {p * 100:.0f} % of them have fewer (baseline: {cq['n']} streams).")
    bshare = metrics.get('bot_like_share_of_viewer_msgs')
    bq = g.get('bot_like_share_of_viewer_msgs', {})
    if bshare is not None and bq.get('n'):
        pb = _percentile(bshare, bq)
        if pb is not None and pb >= 0.90 and bshare >= 0.15:
            sentences.append(f"{bshare * 100:.0f} % of the viewer chat came from bot-like accounts, more than "
                             f"{pb * 100:.0f} % of comparable streams (median {bq['q50'] * 100:.0f} %).")
    if metrics.get('unmatched_jumps'):
        sentences.append(f"The viewer count jumped {metrics['unmatched_jumps']} time(s) by 25 % or more without the chat following.")
    sentences.append('This is a comparison, not proof: some content (background music, sleeping streams) is naturally quiet.')
    return {'level': level, 'percentile': p, 'group': label, 'baseline_n': n_model, 'baseline_median': cq['q50'],
            'sentences': sentences, 'baseline_source': base.get('source')}
