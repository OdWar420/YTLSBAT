#!/usr/bin/env python3
"""
YouTube Livestream Bot Audit Tool — quota safe version
-----------------------------------------------------
Adds: pre-run quota estimate, interactive confirm, batch-size control, hard
unit ceiling, and automatic fallback to no-API enrichment when limit is hit.

Defaults:
- batch-size: 50 (YouTube channels.list max is 50; we cap to 50)
- max-units: 9900 (hard stop)
- confirm before API calls unless --yes is provided

Note on quota reset: Google/YouTube Data API daily quotas reset at midnight
Pacific Time (PT), not your local timezone.

Usage examples
  python ytlive_audit.py --url "https://www.youtube.com/watch?v=ID" --out out \
    --api-key $YT_API_KEY --batch-size 50 --max-units 9900

  # non-interactive (auto-yes) with tighter cap
  python ytlive_audit.py --url "..." --out out --api-key $YT_API_KEY \
    --yes --batch-size 40 --max-units 200

  # dry-run: only estimate API usage, do not call API
  python ytlive_audit.py --url "..." --out out --api-key $YT_API_KEY --dry-run

"""
import argparse
import base64
import io
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime

import numpy as np
import pandas as pd
import requests
from tqdm import tqdm

# Third-party
try:
    from yt_dlp import YoutubeDL
except Exception as e:
    print("[FATAL] yt-dlp not installed. pip install yt-dlp", file=sys.stderr)
    raise

try:
    from chat_downloader import ChatDownloader
except Exception as e:
    print("[FATAL] chat-downloader not installed. pip install chat-downloader", file=sys.stderr)
    raise

# --------------------------- Helpers ---------------------------

def safe_mkdir(path: str):
    os.makedirs(path, exist_ok=True)


def to_png_b64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=160)
    fig.clf()
    import matplotlib.pyplot as plt
    plt.close(fig)
    import base64 as b64
    return f"data:image/png;base64,{b64.b64encode(buf.getvalue()).decode('ascii')}"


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

# --------------------------- Data fetch ---------------------------

def fetch_video_metadata(url: str) -> dict:
    ydl_opts = {
        'skip_download': True,
        'quiet': True,
        'no_warnings': True,
        'forcejson': True,
        'simulate': True,
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        'id': info.get('id'),
        'title': info.get('title'),
        'uploader': info.get('uploader'),
        'uploader_id': info.get('uploader_id'),
        'uploader_url': info.get('uploader_url'),
        'channel_id': info.get('channel_id'),
        'channel_url': info.get('channel_url'),
        'view_count': info.get('view_count'),
        'like_count': info.get('like_count'),
        'duration': info.get('duration'),
        'live_status': info.get('live_status'),
        'upload_date': info.get('upload_date'),
        'release_timestamp': info.get('release_timestamp'),
        'webpage_url': info.get('webpage_url'),
        'categories': info.get('categories'),
        'tags': info.get('tags'),
        'thumbnail': info.get('thumbnail'),
    }


def fetch_chat_replay(url: str) -> pd.DataFrame:
    chat = ChatDownloader().get_chat(url)
    rows = []
    for item in tqdm(chat, desc="Downloading chat", unit="msg", mininterval=0.5):
        try:
            ts = item.get('timestamp')
            ttext = item.get('time_text')
            author = (item.get('author') or {}).get('name')
            author_id = (item.get('author') or {}).get('id')
            # message may be list of runs
            msg = ''
            if isinstance(item.get('message'), list):
                msg = ''.join(p.get('text', '') for p in item['message'])
            elif isinstance(item.get('message'), str):
                msg = item.get('message', '')
            mtype = item.get('message_type') or item.get('type')
            rows.append((ts, ttext, author, author_id, msg, mtype))
        except Exception:
            continue
    df = pd.DataFrame(rows, columns=['timestamp','time_text','author','author_channel_id','message','type'])
    if df.empty:
        return df
    df['timestamp'] = df['timestamp'].astype(float)
    df['message'] = df['message'].fillna('').astype(str)
    df['author'] = df['author'].fillna('')
    df['author_channel_id'] = df['author_channel_id'].fillna('')
    return df

# --------------------------- Analysis ---------------------------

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
        df.groupby(['author','author_channel_id'], dropna=False)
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

# --------------------------- API enrichment with quotas ---------------------------

def enrich_authors_with_api(auth_df: pd.DataFrame, api_key: str | None,
                             batch_size: int, max_units: int, auto_yes: bool,
                             dry_run: bool) -> tuple[pd.DataFrame, int, int, bool]:
    """Return (auth_df_enriched, used_units, planned_calls, used_api)
    used_api False means we skipped enrichment (no api_key or aborted).
    """
    if auth_df.empty or not api_key:
        auth_df = auth_df.copy()
        auth_df['subs'] = np.nan
        auth_df['video_count'] = np.nan
        return auth_df, 0, 0, False

    # unique channel ids
    ids = [aid for aid in auth_df['author_channel_id'].tolist() if aid]
    ids = list(dict.fromkeys(ids))  # de-duplicate, keep order
    U = len(ids)
    if U == 0:
        auth_df = auth_df.copy()
        auth_df['subs'] = np.nan
        auth_df['video_count'] = np.nan
        return auth_df, 0, 0, False

    # enforce batch-size 1..50 (API limit)
    if batch_size < 1:
        batch_size = 1
    if batch_size > 50:
        batch_size = 50

    planned_calls = math.ceil(U / batch_size)
    planned_units = planned_calls  # 1 unit per channels.list call

    print(f"[API] Unique channels to enrich: {U}")
    print(f"[API] Batch size: {batch_size}")
    print(f"[API] Planned calls: {planned_calls} (units: {planned_units})")
    print(f"[API] Max units allowed this run: {max_units}")
    print("[API] Daily quota resets at midnight Pacific Time (PT).")

    if dry_run:
        print("[API] Dry-run: skipping API calls.")
        auth_df = auth_df.copy()
        auth_df['subs'] = np.nan
        auth_df['video_count'] = np.nan
        return auth_df, 0, planned_calls, False

    if planned_units > max_units:
        allowed_calls = max_units
        allowed_ids = allowed_calls * batch_size
        print(f"[API] Limit hit: only {allowed_calls} calls allowed → {allowed_ids} channels will be enriched.")
    else:
        allowed_calls = planned_calls
        allowed_ids = U

    if not auto_yes:
        ans = input(f"Proceed with up to {allowed_calls} calls ({min(allowed_ids,U)} channels)? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):  # abort
            print("[API] Skipping enrichment by user choice.")
            auth_df = auth_df.copy()
            auth_df['subs'] = np.nan
            auth_df['video_count'] = np.nan
            return auth_df, 0, planned_calls, False

    subs_map = {}
    vids_map = {}
    used_calls = 0

    for i in range(0, min(U, allowed_ids), batch_size):
        if used_calls >= allowed_calls:
            break
        chunk = ids[i:i+batch_size]
        url = (
            "https://www.googleapis.com/youtube/v3/channels?part=statistics&id="
            + ','.join(chunk)
            + f"&key={api_key}"
        )
        try:
            r = requests.get(url, timeout=20)
            data = r.json()
            for item in data.get('items', []):
                cid = item['id']
                st = item.get('statistics', {})
                subs_map[cid] = int(st.get('subscriberCount', '0')) if 'subscriberCount' in st else np.nan
                vids_map[cid] = int(st.get('videoCount', '0')) if 'videoCount' in st else np.nan
        except Exception as e:
            print(f"[API] Warning: request failed: {e}")
        used_calls += 1
        # hard stop if we ever exceed max_units (defensive)
        if used_calls >= max_units:
            print("[API] Hard ceiling reached. Stopping API calls and continuing without further enrichment.")
            break

    out = auth_df.copy()
    out['subs'] = out['author_channel_id'].map(subs_map).astype('float')
    out['video_count'] = out['author_channel_id'].map(vids_map).astype('float')
    return out, used_calls, planned_calls, True

# --------------------------- Reporting ---------------------------

def render_report(meta: dict, df_chat: pd.DataFrame, ts_df: pd.DataFrame,
                   auth_df: pd.DataFrame, phrase_df: pd.DataFrame, outdir: str) -> str:
    import matplotlib.pyplot as plt
    plt.switch_backend('Agg')

    # Plots
    img1 = ''
    img2 = ''
    if not ts_df.empty:
        fig1 = plt.figure(figsize=(10, 3.2))
        plt.plot(ts_df['minute'], ts_df['messages'])
        plt.xlabel('Minute')
        plt.ylabel('Messages/min')
        plt.title('Chat throughput')
        img1 = to_png_b64(fig1)

        fig2 = plt.figure(figsize=(10, 3.2))
        plt.plot(ts_df['minute'], ts_df['unique_authors'])
        plt.xlabel('Minute')
        plt.ylabel('Unique authors/min')
        plt.title('Author diversity over time')
        img2 = to_png_b64(fig2)

    total_msgs = int(len(df_chat))
    total_authors = int(df_chat['author'].nunique()) if not df_chat.empty else 0
    gini = gini_coefficient(auth_df['messages'].values) if 'messages' in auth_df.columns and not auth_df.empty else 0.0

    # Bot score
    if not auth_df.empty and 'messages' in auth_df.columns:
        adf = auth_df.copy()
        adf['bot_score'] = adf.apply(bot_like_score, axis=1)
        topbots = adf.sort_values('bot_score', ascending=False)
    else:
        topbots = pd.DataFrame()

    def esc(s):
        return (str(s) if s is not None else '').replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')

    def table_html(df: pd.DataFrame, cols, max_rows: int = 50):
        if df is None or df.empty:
            return '<p><i>No data</i></p>'
        df2 = df.loc[:, [c for c in cols if c in df.columns]].head(max_rows)
        th = ''.join(f'<th>{esc(c)}</th>' for c in df2.columns)
        trs = []
        for _, row in df2.iterrows():
            tds = ''.join(f'<td>{esc(row.get(c, ""))}</td>' for c in df2.columns)
            trs.append(f'<tr>{tds}</tr>')
        return f'<table><thead><tr>{th}</tr></thead><tbody>' + ''.join(trs) + '</tbody></table>'

    css = """
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif; margin: 24px; }
    .kpi { display:flex; gap:20px; flex-wrap:wrap; margin: 12px 0 18px; }
    .k { padding:10px 14px; border:1px solid #eee; border-radius:10px; background:#fafafa; }
    img.plot { max-width: 100%; height: auto; border:1px solid #eee; border-radius:8px; }
    table { border-collapse: collapse; width: 100%; margin: 10px 0 24px; }
    th, td { border: 1px solid #ddd; padding: 6px 8px; font-size: 14px; }
    th { background: #f4f4f4; text-align:left; }
    .note { color:#666; font-size:13px; }
    """

    html = [
        '<!doctype html><html><head><meta charset="utf-8"><title>YT Livestream Bot Audit</title>',
        f'<style>{css}</style></head><body>',
        '<h1>YouTube Livestream Bot Audit</h1>',
        '<div class="kpi">',
        f'<div class="k"><b>Title:</b> {esc(meta.get("title"))}</div>',
        f'<div class="k"><b>Channel:</b> {esc(meta.get("uploader"))}</div>',
        f'<div class="k"><b>Views:</b> {esc(meta.get("view_count"))}</div>',
        f'<div class="k"><b>Likes:</b> {esc(meta.get("like_count"))}</div>',
    ]
    if meta.get('duration'):
        dur = int(meta['duration'])
        html.append(f'<div class="k"><b>Duration:</b> {dur//3600:d}h {(dur%3600)//60:d}m {dur%60:d}s</div>')
    html.append('</div>')

    html.append('<h2>Chat overview</h2>')
    html.append('<div class="kpi">')
    html.append(f'<div class="k"><b>Total messages:</b> {total_msgs}</div>')
    html.append(f'<div class="k"><b>Unique authors:</b> {total_authors}</div>')
    html.append(f'<div class="k"><b>Gini(author activity):</b> {gini:.3f}</div>')
    if not ts_df.empty:
        html.append(f'<div class="k"><b>Avg messages/min:</b> {ts_df["messages"].mean():.1f}</div>')
    html.append('</div>')

    if img1:
        html.append('<h3>Messages per minute</h3>')
        html.append(f'<img class="plot" src="{img1}" />')
    if img2:
        html.append('<h3>Unique authors per minute</h3>')
        html.append(f'<img class="plot" src="{img2}" />')

    phrase_df = top_repeated_phrases(df_chat)
    html.append('<h2>Top repeated messages</h2>')
    html.append(table_html(phrase_df, ['phrase','count'], max_rows=25))

    html.append('<h2>Likely bot accounts (heuristic)</h2>')
    cols = ['author','author_channel_id','messages','avg_gap_s','repetition_ratio','avg_len','msg_entropy','subs','video_count','bot_score']
    html.append(table_html(topbots, cols, max_rows=100))
    html.append('<p class="note">Quota note: YouTube Data API quotas reset daily at midnight Pacific Time (PT).</p>')

    html.append('</body></html>')
    out_html = os.path.join(outdir, 'report.html')
    with open(out_html, 'w', encoding='utf-8') as f:
        f.write('\n'.join(html))
    return out_html

# --------------------------- Main ---------------------------

def main():
    ap = argparse.ArgumentParser(description="Audit a past YouTube livestream for fake viewers via chat analysis")
    ap.add_argument('--url', required=True, help='YouTube video URL or ID')
    ap.add_argument('--out', required=True, help='Output directory')
    ap.add_argument('--api-key', default=os.environ.get('YT_API_KEY', ''), help='YouTube Data API v3 key (optional)')
    ap.add_argument('--batch-size', type=int, default=50, help='channels.list batch size (1..50, capped to 50)')
    ap.add_argument('--max-units', type=int, default=9900, help='Hard ceiling on API units (1 unit per call)')
    ap.add_argument('--yes', action='store_true', help='Do not prompt for confirmation before API calls')
    ap.add_argument('--dry-run', action='store_true', help='Estimate API usage, do not perform API calls')

    args = ap.parse_args()

    safe_mkdir(args.out)

    print('[1/6] Fetching video metadata...')
    meta = fetch_video_metadata(args.url)

    print('[2/6] Downloading chat replay...')
    try:
        df_chat = fetch_chat_replay(args.url)
    except Exception as e:
        print(f'[WARN] Chat replay not available or failed: {e}')
        df_chat = pd.DataFrame(columns=['timestamp','time_text','author','author_channel_id','message','type'])

    chat_csv = os.path.join(args.out, 'chat.csv')
    df_chat.to_csv(chat_csv, index=False)

    print('[3/6] Computing aggregates...')
    ts_df = minute_bins(df_chat)
    ts_csv = os.path.join(args.out, 'timeseries.csv')
    ts_df.to_csv(ts_csv, index=False)

    auth_df = authors_stats(df_chat)

    print('[4/6] Optional API enrichment...')
    enriched_df, used_units, planned_calls, used_api = enrich_authors_with_api(
        auth_df, args.api_key or None, args.batch_size, args.max_units, args.yes, args.dry_run
    )
    authors_csv = os.path.join(args.out, 'authors.csv')
    enriched_df.to_csv(authors_csv, index=False)

    print('[5/6] Rendering report...')
    report_path = render_report(meta, df_chat, ts_df, enriched_df, top_repeated_phrases(df_chat), args.out)

    print('[6/6] Done.')
    print('Outputs:')
    print('  ', report_path)
    print('  ', chat_csv)
    print('  ', authors_csv)
    print('  ', ts_csv)
    if used_api:
        print(f"[API] Calls used: {used_units} (planned: {planned_calls}). Daily reset: midnight PT.")
    else:
        print('[API] No API calls performed (no key, user skipped, or dry-run).')

if __name__ == '__main__':
    main()
