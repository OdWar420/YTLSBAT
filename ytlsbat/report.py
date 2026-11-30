"""Static HTML report."""
from __future__ import annotations

import io
import os

import numpy as np
import pandas as pd

from .score import bot_scores
from .signals import gini_coefficient, top_repeated_phrases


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
        adf['bot_score'] = bot_scores(adf)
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
