"""Static HTML report."""
from __future__ import annotations

import io
import os
import time

import numpy as np
import pandas as pd

from .score import SCORE_THRESHOLD, explain_scores
from .signals import STAFF_CLASSES, creation_clusters, gini_coefficient, stream_summary, top_repeated_phrases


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


def coordination_html(coord: dict, table_html) -> str:
    """Shared 'Accounts acting together' section."""
    parts = ['<h2>Accounts acting together</h2>']
    b, p, f = coord['copy_bursts'], coord['synchronized_presence'], coord['name_families']
    if b.empty and p.empty and f.empty:
        parts.append('<p>No copy bursts, synchronised groups or name families found.</p>')
        return ''.join(parts)
    if not b.empty:
        parts.append('<h3>Same message from several accounts within seconds</h3>')
        parts.append(table_html(b, ['text', 'accounts', 'messages', 'start_s', 'span_s'], max_rows=30))
        parts.append('<p class="note">Fans chant together too (greetings, hype lines). Look for promotional or '
                     'generic lines repeated by accounts that otherwise never talk.</p>')
    if not p.empty:
        parts.append('<h3>Accounts that start and stop chatting in the same minutes</h3>')
        parts.append(table_html(p, ['first_minute', 'last_minute', 'accounts', 'messages', 'examples'], max_rows=30))
    if not f.empty:
        parts.append('<h3>Handles built from one template</h3>')
        parts.append(table_html(f, ['pattern', 'accounts', 'messages', 'examples'], max_rows=30))
    return ''.join(parts)


def render_channel_report(channel: str, trend: pd.DataFrame, outdir: str) -> str:
    import html as _html
    import matplotlib.pyplot as plt
    plt.switch_backend('Agg')
    esc = lambda s: _html.escape('' if s is None else str(s))  # noqa: E731
    img = ''
    if len(trend) >= 2:
        fig, ax1 = plt.subplots(figsize=(10, 3.4))
        x = range(len(trend))
        ax1.plot(x, trend['chatters_per_1000_views'], marker='o', color='#1f77b4', lw=2)
        ax1.set_ylabel('Chatters per 1,000 views', color='#1f77b4'); ax1.set_ylim(bottom=0)
        ax2 = ax1.twinx()
        ax2.plot(x, trend['bot_like_share'] * 100, marker='s', color='#d62728', lw=1.5, ls='--')
        ax2.set_ylabel('Bot-like share of chat (%)', color='#d62728'); ax2.set_ylim(0, 100)
        ax1.set_xticks(list(x)); ax1.set_xticklabels(trend['date'], rotation=35, ha='right', fontsize=8)
        ax1.set_title('Trend over recent streams')
        img = to_png_b64(fig)
    rows = ''.join('<tr>' + ''.join(f'<td>{esc(v)}</td>' for v in r) + '</tr>' for r in trend.itertuples(index=False))
    th = ''.join(f'<th>{esc(c)}</th>' for c in trend.columns)
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>YTLSBAT channel audit</title>
<style>body{{font-family:system-ui,Segoe UI,Roboto,Arial,sans-serif;margin:24px}} img{{max-width:100%;border:1px solid #eee;border-radius:8px}}
table{{border-collapse:collapse;width:100%;margin:10px 0 24px}}th,td{{border:1px solid #ddd;padding:6px 8px;font-size:13px}}th{{background:#f4f4f4;text-align:left}}
.note{{color:#666;font-size:13px}}</style></head><body>
<h1>Channel audit: {esc(channel)}</h1>
{f'<img src="{img}">' if img else ''}
<table><thead><tr>{th}</tr></thead><tbody>{rows}</tbody></table>
<p class="note">Replays only show the total view count, not how many watched at the same time, so "chatters per 1,000 views"
is mainly useful as a trend within one channel. For the viewer side, run <code>ytlsbat check</code> while the channel is live.</p>
</body></html>"""
    path = os.path.join(outdir, 'channel_report.html')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(html)
    return path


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
        adf = adf if 'suspicion' in adf.columns else explain_scores(adf, df_chat)
        is_staff = adf['author_class'].isin(STAFF_CLASSES) if 'author_class' in adf.columns else pd.Series(False, index=adf.index)
        topbots = adf[~is_staff & (adf['suspicion'] > 0)].sort_values(['suspicion', 'messages'], ascending=False)
        staff = adf[is_staff].sort_values('messages', ascending=False)
    else:
        topbots = pd.DataFrame()
        staff = pd.DataFrame()
    summary = stream_summary(df_chat, auth_df) if not auth_df.empty else {}
    from .coord import coordination_summary
    coord = coordination_summary(df_chat, auth_df) if not auth_df.empty and not df_chat.empty else None
    clusters = creation_clusters(auth_df) if not auth_df.empty else pd.DataFrame()

    def esc(s):
        return (str(s) if s is not None else '').replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')

    def fmt(v):
        if isinstance(v, (float, np.floating)):
            if np.isnan(v):
                return ''
            return f'{v:,.0f}' if abs(v) >= 100 else f'{v:.2f}'
        return v

    def table_html(df: pd.DataFrame, cols, max_rows: int = 50):
        if df is None or df.empty:
            return '<p><i>No data</i></p>'
        df2 = df.loc[:, [c for c in cols if c in df.columns]].head(max_rows)
        th = ''.join(f'<th>{esc(c)}</th>' for c in df2.columns)
        trs = []
        for _, row in df2.iterrows():
            tds = ''.join(f'<td>{esc(fmt(row.get(c, "")))}</td>' for c in df2.columns)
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

    if summary.get('messages'):
        html.append('<h2>Who is chatting</h2>')
        html.append('<div class="kpi">')
        html.append(f'<div class="k"><b>Viewer messages:</b> {summary["viewer_messages"]} from {summary["viewer_authors"]} accounts</div>')
        html.append(f'<div class="k"><b>Bot-like viewer accounts:</b> {summary["bot_like_authors"]} '
                    f'({summary["bot_like_share_of_viewer_msgs"] * 100:.1f} % of viewer messages)</div>')
        html.append(f'<div class="k"><b>Channel staff &amp; chat bots:</b> {summary["staff_authors"]} accounts, {summary["staff_messages"]} messages (not counted as viewers)</div>')
        html.append(f'<div class="k"><b>Default avatar:</b> {summary["default_avatar_share"] * 100:.0f} % of viewer accounts</div>')
        html.append('</div>')

    html.append('<h2>Likely bot accounts (heuristic)</h2>')
    cols = ['author', 'messages', 'suspicion', 'reasons', 'account_created', 'subs']
    html.append(table_html(topbots, cols, max_rows=100))
    html.append(f'<p class="note">Suspicion 0-100; accounts at {SCORE_THRESHOLD} or more count as bot-like. Reasons list exactly '
                'what added (or, marked −, removed) points: repeats, very short messages, fast or clockwork timing, tiny '
                'vocabulary, default avatar, auto-generated name, account age, membership. All per-account numbers are '
                'in authors.csv. Owner, moderators and known chat bots are listed separately below.</p>')

    if not staff.empty:
        html.append('<h2>Channel staff and chat bots</h2>')
        html.append(table_html(staff, ['author', 'author_class', 'messages', 'avg_gap_s', 'repetition_ratio'], max_rows=50))

    if coord is not None:
        html.append(coordination_html(coord, table_html))

    if not clusters.empty:
        html.append('<h2>Accounts created close together</h2>')
        html.append('<p class="note">Groups of 5+ chatting accounts created within 7 days of each other (from API enrichment).</p>')
        html.append(table_html(clusters, ['start', 'end', 'accounts', 'messages'], max_rows=50))
    html.append('<p class="note">Quota note: YouTube Data API quotas reset daily at midnight Pacific Time (PT).</p>')

    html.append('</body></html>')
    out_html = os.path.join(outdir, 'report.html')
    with open(out_html, 'w', encoding='utf-8') as f:
        f.write('\n'.join(html))
    return out_html


def render_live_report(check, outdir: str) -> str:
    """HTML report for a live check: viewers vs chat over the check window."""
    import html as _html
    import matplotlib.pyplot as plt
    plt.switch_backend('Agg')
    m, meta, mins = check.metrics, check.meta, check.minutes
    esc = lambda s: _html.escape('' if s is None else str(s))  # noqa: E731

    img = ''
    if not mins.empty:
        from matplotlib.ticker import MaxNLocator
        fig, ax1 = plt.subplots(figsize=(10, 3.4))
        ax2 = ax1.twinx()
        ax1.set_zorder(ax2.get_zorder() + 1); ax1.patch.set_visible(False)
        ax2.bar(mins['minute'], mins['chatters'], color='#d9aa55', alpha=.55, width=.7)
        ax1.plot(mins['minute'], mins['viewers'], color='#1f77b4', lw=2.5, marker='o')
        vmax = float(np.nanmax(mins['viewers'])) if mins['viewers'].notna().any() else 1.0
        ax1.set_ylim(0, vmax * 1.25)
        ax2.set_ylim(0, max(float(mins['chatters'].max()), 1.0) * 1.25)
        ax1.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax2.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax1.set_xlabel('Minute of the check')
        ax1.set_ylabel('Concurrent viewers (line)', color='#1f77b4')
        ax2.set_ylabel('Chatters per minute (bars)', color='#a87a35')
        ax1.set_title('Viewers vs chatters')
        img = to_png_b64(fig)

    def kpi(label, value):
        return f'<div class="k"><b>{esc(label)}:</b> {esc(value)}</div>'

    started = time.strftime('%Y-%m-%d %H:%M', time.localtime(meta.get('check_started', 0)))
    rows = ''.join(
        f"<tr><td>{j['minute']}</td><td>{j['viewers_before']:,} → {j['viewers_after']:,}</td>"
        f"<td>{j['messages_before']} → {j['messages_after']}</td><td>{'yes' if j['chat_follows'] else '<b>no</b>'}</td></tr>"
        for j in m.get('viewer_jumps', []))
    top = ''
    if check.authors is not None and not check.authors.empty:
        a = check.authors.sort_values('messages', ascending=False).head(15)
        a = a if 'suspicion' in a.columns else explain_scores(a, check.chat)
        top = ''.join(f"<tr><td>{esc(r.author)}</td><td>{esc(r.author_class)}</td><td>{int(r.messages)}</td>"
                      f"<td>{int(r.suspicion)}</td><td>{esc(r.reasons)}</td></tr>" for r in a.itertuples())
    cpk = m.get('chatters_per_1000_viewers')
    live_coord = ''
    if check.chat is not None and not check.chat.empty and check.authors is not None and not check.authors.empty:
        from .coord import coordination_summary

        def _tbl(df, cols, max_rows=30):
            head = ''.join(f'<th>{esc(c)}</th>' for c in cols)
            body = ''.join('<tr>' + ''.join(f'<td>{esc(getattr(r, c))}</td>' for c in cols) + '</tr>'
                           for r in df.head(max_rows).itertuples())
            return f'<table><tr>{head}</tr>{body}</table>'
        live_coord = coordination_html(coordination_summary(check.chat, check.authors), _tbl)
    v = getattr(check, 'verdict', None) or {}
    colors = {'far_below': '#b42318', 'below': '#b54708', 'normal': '#067647', 'unknown': '#555'}
    verdict_html = ''
    if v.get('sentences'):
        items = ''.join(f'<li>{esc(t)}</li>' for t in v['sentences'])
        verdict_html = (f'<div style="border-left:5px solid {colors.get(v.get("level"), "#555")};padding:6px 14px;margin:8px 0 18px;'
                        f'background:#fafafa"><b>Compared with other live streams</b><ul>{items}</ul>'
                        f'<span class="note">Baseline: {esc(v.get("baseline_source"))}</span></div>')
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>YTLSBAT live check</title>
<style>body{{font-family:system-ui,Segoe UI,Roboto,Arial,sans-serif;margin:24px;max-width:1100px}}
.kpi{{display:flex;gap:14px;flex-wrap:wrap;margin:12px 0 18px}}.k{{padding:10px 14px;border:1px solid #eee;border-radius:10px;background:#fafafa}}
.big{{font-size:28px;font-weight:800}} img{{max-width:100%;border:1px solid #eee;border-radius:8px}}
table{{border-collapse:collapse;width:100%;margin:10px 0 24px}}th,td{{border:1px solid #ddd;padding:6px 8px;font-size:14px}}th{{background:#f4f4f4;text-align:left}}
.note{{color:#666;font-size:13px}}</style></head><body>
<h1>Live check</h1>
<p><b>{esc(meta.get('title'))}</b><br>{esc(meta.get('uploader'))} · {esc(meta.get('webpage_url'))}<br>
Checked {started}, {m.get('duration_min')} min, {m.get('samples')} viewer samples.</p>
<div class="kpi">
<div class="k"><div class="big">{cpk if cpk is not None else '–'}</div>chatters per 1,000 viewers</div>
<div class="k"><div class="big">{m.get('avg_viewers') or 0:,}</div>average viewers ({m.get('min_viewers') or 0:,}–{m.get('max_viewers') or 0:,})</div>
<div class="k"><div class="big">{m.get('viewer_chatters', 0):,}</div>viewers who chatted</div>
<div class="k"><div class="big">{m.get('messages_per_min', 0)}</div>messages per minute</div>
<div class="k"><div class="big">{(m.get('bot_like_share_of_viewer_msgs') or 0) * 100:.0f} %</div>of viewer chat from bot-like accounts</div>
</div>
{verdict_html}
{f'<img src="{img}">' if img else ''}
<h2>Viewer jumps</h2>
{'<table><tr><th>Minute</th><th>Viewers</th><th>Messages that minute</th><th>Chat follows?</th></tr>' + rows + '</table>' if rows else '<p>No viewer jumps of 25 % or more during the check.</p>'}
{live_coord}
<h2>Most active chatters</h2>
{'<table><tr><th>Author</th><th>Role</th><th>Messages</th><th>Suspicion</th><th>Why</th></tr>' + top + '</table>' if top else '<p><i>No chat during the check.</i></p>'}
<p class="note">Chatters per 1,000 viewers = how many different viewers wrote in the chat per minute (channel staff and
known chat bots excluded), divided by the concurrent viewer count that minute, times 1,000, averaged over the check.
Being a per-minute average, it does not depend on how long the check ran (5+ minutes recommended). Compare it with streams of a similar size: a very low
value means many viewers who never interact. It is evidence to look closer, not proof on its own.</p>
</body></html>"""
    path = os.path.join(outdir, 'live_report.html')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(html)
    return path


def html_to_pdf(html_path: str) -> str | None:
    """Print an HTML report to PDF with Playwright (optional: pip install 'ytlsbat[pdf]' && playwright install chromium)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('[pdf] Playwright is not installed: pip install "ytlsbat[pdf]" && playwright install chromium '
              '(or open the HTML report and print it to PDF).')
        return None
    from pathlib import Path
    src = Path(html_path).resolve()
    out = src.with_suffix('.pdf')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(src.as_uri())
        page.pdf(path=str(out), format='A4', print_background=True,
                 margin={'top': '14mm', 'bottom': '14mm', 'left': '12mm', 'right': '12mm'})
        browser.close()
    return str(out)
