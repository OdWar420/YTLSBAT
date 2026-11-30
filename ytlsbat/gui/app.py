# ytlsbat/gui/app.py — YTLSBAT GUI (Streamlit). English-only UI.
#
# Run:  ytlsbat gui   (or: streamlit run ytlsbat_gui.py)
#
# Paste a finished stream (replay audit) or a live stream (live check), or upload CSVs from the CLI.
# All analysis comes from the ytlsbat package; this file only presents it.

import io
import logging
import os
import re
import sys
import time
import zipfile

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from PIL import Image
from wordcloud import WordCloud

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from ytlsbat.coord import coordination_summary  # noqa: E402
from ytlsbat.score import SCORE_THRESHOLD, bot_scores, explain_scores  # noqa: E402
from ytlsbat.signals import STAFF_CLASSES, authors_stats, stream_summary  # noqa: E402

st.set_page_config(page_title="YTLSBAT", layout="wide")
log = logging.getLogger("ytlsbat.gui")

st.markdown(
    """
    <style>
      div[data-testid="stMetricLabel"] > span { font-size: 1.0rem; font-weight: 700; }
      .stDataFrame thead th { text-align: center !important; font-weight: 700 !important; }
      .verdict { border-left: 6px solid var(--c); padding: .6rem 1rem; margin: .4rem 0 1rem; background: rgba(127,127,127,.08); border-radius: 6px; }
      .ytl-footer { color: #9a9a9a; text-align: center; font-size: .9rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

PROMO_RX = re.compile(r"\b(member|subscribe|sub|join|donate|sponsor|promo|discount|code|merch|like\s+and\s+subscribe)\b", re.IGNORECASE)
LEVEL_COLORS = {'far_below': '#d92d20', 'below': '#f79009', 'normal': '#12b76a', 'unknown': '#98a2b3'}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def normalize_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    """df['t_norm'] = seconds since the first message, from df['timestamp'] (various units)."""
    if 't_norm' in df.columns:
        return df
    if 'timestamp' not in df.columns:
        raise ValueError("CSV must contain a 'timestamp' column")
    s = pd.to_numeric(df['timestamp'], errors='coerce')
    if s.notna().sum() == 0:
        ts = pd.to_datetime(df['timestamp'], errors='coerce')
        df['t_norm'] = (ts - ts.min()).dt.total_seconds()
        return df
    s = s.fillna(s.min())
    if s.max() > 1e12:
        df['t_norm'] = (s - s.min()) / 1e6
    elif s.max() > 1e9:
        df['t_norm'] = (s - s.min()) / 1e3
    else:
        df['t_norm'] = s - s.min()
    return df


def collapse_stretch(text: str) -> str:
    return re.sub(r'(.)\1{2,}', r'\1\1', str(text))


def format_hms(seconds: float, drop_seconds: bool = False) -> str:
    if seconds < 0 or not np.isfinite(seconds):
        return "0:00:00"
    s = int(seconds)
    out = f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return out[:-3] if drop_seconds else out


def make_activity(df: pd.DataFrame, target_secs: int, max_intervals: int, auto_adjust: bool):
    """(activity df with sec,count; interval actually used). Safe for empty input."""
    if df.empty or df['t_norm'].isna().all():
        return pd.DataFrame({"sec": [], "count": []}), max(1, int(target_secs))
    span = float(df['t_norm'].max() - df['t_norm'].min())
    span = 1.0 if (not np.isfinite(span) or span <= 0) else span
    win = max(1, int(target_secs))
    if auto_adjust:
        while span / win > max_intervals:
            win *= 2
    start = float(df['t_norm'].min())
    edges = np.arange(start, float(df['t_norm'].max()) + win, win, dtype=float)
    if edges.size < 2:
        edges = np.array([start, start + win], dtype=float)
    counts, _ = np.histogram(df['t_norm'].values, bins=edges)
    return pd.DataFrame({"sec": (edges[:-1] + edges[1:]) / 2.0, "count": counts}), win


def x_for(sec: pd.Series, unit: str) -> pd.Series:
    return sec / {'Minutes': 60.0, 'Hours': 3600.0}.get(unit, 1.0)


def x_title(unit: str) -> str:
    return {'Seconds': 'Seconds since start', 'Minutes': 'Minutes since start',
            'Hours': 'Hours since start', 'H:MM': 'H:MM since start'}[unit]


def legend_below():
    return dict(orientation='h', yanchor='top', y=-0.22, xanchor='left', x=0)


def verdict_box(v: dict):
    if not v or not v.get('sentences'):
        return
    items = ''.join(f'<li>{s}</li>' for s in v['sentences'])
    st.markdown(f"<div class='verdict' style='--c:{LEVEL_COLORS.get(v.get('level'), '#98a2b3')}'>"
                f"<b>Compared with other live streams</b><ul>{items}</ul>"
                f"<small>Baseline: {v.get('baseline_source')}</small></div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Data loading (cached)
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def load_replay(url: str):
    from ytlsbat.fetch import fetch_chat_replay, fetch_video_metadata
    meta = fetch_video_metadata(url, prefer_cache=True)
    chat = fetch_chat_replay(url, meta)
    return meta, chat


def analyse(chat: pd.DataFrame, auth: pd.DataFrame | None = None):
    if auth is None:
        auth = authors_stats(chat)
    if 'suspicion' not in auth.columns:
        auth = explain_scores(auth, chat)
    return auth


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

st.sidebar.markdown("<h1 style='text-align:center;font-size:40px;font-weight:bold;'>Settings</h1>", unsafe_allow_html=True)
lowercase = st.sidebar.checkbox("Normalize case (a→A)", value=True, help="Treat ‘Hi’ and ‘hi’ as the same.")
stretch = st.sidebar.checkbox("Collapse repeated letters", value=True, help="Turns ‘YOOOO’ into ‘YOO’.")
c1, c2 = st.sidebar.columns(2)
with c1:
    target_secs = st.number_input("Time interval (seconds)", min_value=1, value=60, step=1,
                                  help="Each point on the chart summarizes this many seconds. Bigger = smoother.")
with c2:
    max_intervals_cap = st.number_input("Maximum intervals", min_value=50, value=5000, step=50,
                                        help="Auto‑fit widens the interval if the chart would need more points than this.")
auto_adjust = st.sidebar.checkbox("Auto‑fit intervals for speed", value=True)
unit = st.sidebar.radio("Time unit", ["Seconds", "Minutes", "Hours", "H:MM"], index=1)
start_s = st.sidebar.number_input("Start time (sec)", min_value=0, value=0, step=1)
end_s = st.sidebar.number_input("End time (sec, -1 = end)", min_value=-1, value=-1, step=1)
top_limit = st.sidebar.slider("Top messages to show", 10, 1000, 200)
show_all = st.sidebar.checkbox("Show all messages", value=False)
st.sidebar.markdown("---")
st.sidebar.subheader("Message filters")
inc_kw = st.sidebar.text_input("Include keywords", help="Comma separated. Empty = keep all.")
exc_kw = st.sidebar.text_input("Exclude keywords", help="Comma separated.")
adv_inc = st.sidebar.text_input("Advanced include pattern (regex)")
adv_exc = st.sidebar.text_input("Advanced exclude pattern (regex)")
st.sidebar.markdown("---")
min_msgs_filter = st.sidebar.number_input("Minimum messages per author", min_value=0, max_value=1000, value=2)
min_susp = st.sidebar.slider("Minimum suspicion (0–100)", 0, 100, 0,
                             help=f"0 = show everyone. Accounts at {SCORE_THRESHOLD}+ count as bot-like.")
st.sidebar.markdown("---")
if st.sidebar.button("Start over"):
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.rerun()

# ---------------------------------------------------------------------------
# Source
# ---------------------------------------------------------------------------

st.title("YTLSBAT — YouTube Livestream Bot Audit")
st.caption("Does a stream's viewer count match its chat? Paste a stream, or upload CSVs made by the command line tool.")

source = st.radio("Source", ["Finished stream (URL)", "Live stream (URL)", "Upload CSV files"],
                  horizontal=True, key="source", label_visibility="collapsed")

if source == "Finished stream (URL)":
    col_u, col_b = st.columns([5, 1])
    with col_u:
        url = st.text_input("Replay URL", key="replay_url", placeholder="https://www.youtube.com/watch?v=...",
                            label_visibility="collapsed")
    with col_b:
        go_btn = st.button("Analyze", key="analyze_replay", type="primary", width="stretch")
    if go_btn and url.strip():
        with st.spinner("Downloading chat replay (cached after the first time)…"):
            try:
                meta, chat = load_replay(url.strip())
                st.session_state['data'] = {'meta': meta, 'chat': chat, 'auth': None, 'kind': 'replay'}
                st.session_state.pop('live', None)
            except Exception as e:
                st.error(f"Could not analyse this stream: {e}")

elif source == "Live stream (URL)":
    col_u, col_m, col_b = st.columns([4, 1.4, 1.2])
    with col_u:
        lurl = st.text_input("Live URL", key="live_url", placeholder="https://www.youtube.com/watch?v=...  or  /@channel/live",
                             label_visibility="collapsed")
    with col_m:
        minutes = st.slider("Minutes", 1, 30, 10, key="live_minutes")
    with col_b:
        live_btn = st.button("Start live check", key="start_live", type="primary", width="stretch")
    st.caption("Reads the viewer count every minute while recording the chat. Keep this tab open until it finishes."
               + (" Checks shorter than 5 minutes are noisy." if minutes < 5 else ""))
    if live_btn and lurl.strip():
        from ytlsbat.baseline import bucket, category_of, compare
        from ytlsbat.live import run_check
        from ytlsbat.store import save_live_check
        from ytlsbat.fetch import cache_dir
        with st.status(f"Live check running for {minutes} min…", expanded=True) as status:
            try:
                chk = run_check(lurl.strip(), minutes=minutes, workdir=cache_dir() / 'gui_live',
                                progress=lambda m: status.write(m.replace('[live] ', '')))
                chk.metrics['category'] = category_of(chk.meta)
                chk.metrics['bucket'] = bucket(chk.metrics.get('avg_viewers'))
                chk.verdict = compare(chk.metrics, chk.metrics['category'])
                save_live_check(chk)
                st.session_state['live'] = chk
                st.session_state['data'] = {'meta': chk.meta, 'chat': chk.chat, 'auth': None, 'kind': 'live'}
                status.update(label="Live check finished", state="complete")
            except Exception as e:
                status.update(label=f"Live check failed: {e}", state="error")

else:
    st.markdown("**chat.csv** (required) and **authors.csv** (optional) from `ytlsbat audit`")
    up_chat = st.file_uploader("Upload chat.csv", type=["csv"], key="chat_csv")
    up_auth = st.file_uploader("Upload authors.csv", type=["csv"], key="authors_csv")
    if up_chat is not None:
        chat_df = pd.read_csv(up_chat)
        auth_df = pd.read_csv(up_auth) if up_auth is not None else None
        st.session_state['data'] = {'meta': {}, 'chat': chat_df, 'auth': auth_df, 'kind': 'csv'}

data = st.session_state.get('data')
if not data:
    st.info("Paste a stream URL above (or upload chat.csv) to begin.")
    st.stop()

# ---------------------------------------------------------------------------
# Prepare
# ---------------------------------------------------------------------------

meta, df = data['meta'], data['chat'].copy()
if 'message' not in df.columns or 'author' not in df.columns:
    st.error("chat.csv must contain 'message' and 'author' columns.")
    st.stop()
if df.empty:
    st.warning("This stream has no chat messages.")
    st.stop()
for c in ('author_channel_id',):
    if c not in df.columns:
        df[c] = ''
df['message'] = df['message'].fillna('').astype(str)
df['author'] = df['author'].fillna('').astype(str)
df['author_channel_id'] = df['author_channel_id'].fillna('').astype(str)

auth = data['auth']
if auth is None:
    auth = analyse(df)
else:
    if 'author_class' not in auth.columns:
        auth['author_class'] = 'viewer'
    if 'suspicion' not in auth.columns:
        auth = explain_scores(auth, df) if {'messages', 'avg_len'}.issubset(auth.columns) else auth.assign(
            suspicion=(bot_scores(auth) * 100 / 7).clip(0, 100).round(), reasons='(v1 authors.csv)')
for c in ('author', 'author_channel_id'):
    auth[c] = auth[c].fillna('').astype(str) if c in auth.columns else ''

msgs = df['message']
if lowercase:
    msgs = msgs.str.casefold()
if stretch:
    msgs = msgs.apply(collapse_stretch)
df['message_n'] = msgs
df = normalize_timestamps(df)
end_eff = float(df['t_norm'].max()) if end_s < 0 else min(float(df['t_norm'].max()), float(end_s))
df_v = df[(df['t_norm'] >= float(start_s)) & (df['t_norm'] <= end_eff)].copy()

for kw, keep in ((inc_kw, True), (exc_kw, False)):
    kws = [k.strip() for k in kw.split(',') if k.strip()]
    if kws:
        hit = df_v['message_n'].str.contains('|'.join(map(re.escape, kws)), case=False, regex=True, na=False)
        df_v = df_v[hit if keep else ~hit]
for pat, keep in ((adv_inc, True), (adv_exc, False)):
    if pat.strip():
        try:
            hit = df_v['message_n'].str.contains(pat, flags=re.IGNORECASE, regex=True, na=False)
            df_v = df_v[hit if keep else ~hit]
        except re.error as e:
            st.warning(f"Pattern error: {e}")
df_v['ad_flag'] = df_v['message_n'].map(lambda m: bool(PROMO_RX.search(m)))

staff_mask = auth['author_class'].isin(STAFF_CLASSES)
staff_names = set(auth.loc[staff_mask, 'author'])
flag_threshold = max(min_susp, SCORE_THRESHOLD) if min_susp else SCORE_THRESHOLD
flagged_names = set(auth.loc[~staff_mask & (auth['suspicion'] >= flag_threshold), 'author'])
summary = stream_summary(df, auth)

if meta.get('title'):
    st.markdown(f"#### {meta.get('title')}")
    st.caption(f"{meta.get('uploader') or ''} · {meta.get('webpage_url') or ''}")

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------

live = st.session_state.get('live') if data.get('kind') == 'live' else None
tab_names = (["Live check"] if live is not None else []) + ["Overview", "Accounts", "Acting together", "Messages", "History"]
tabs = dict(zip(tab_names, st.tabs(tab_names)))

if live is not None:
    with tabs["Live check"]:
        m = live.metrics
        verdict_box(live.verdict)
        k = st.columns(5)
        k[0].metric("Chatters per 1,000 viewers", m.get('chatters_per_1000_viewers'))
        k[1].metric("Average viewers", f"{m.get('avg_viewers') or 0:,}")
        k[2].metric("Viewers who chatted", f"{m.get('viewer_chatters', 0):,}")
        k[3].metric("Messages / min", m.get('messages_per_min'))
        k[4].metric("Bot-like share", f"{(m.get('bot_like_share_of_viewer_msgs') or 0) * 100:.0f} %")
        mins = live.minutes
        if not mins.empty:
            fig = go.Figure()
            fig.add_trace(go.Bar(x=mins['minute'], y=mins['chatters'], name='Chatters per minute',
                                 marker_color='#d9aa55', opacity=.6, yaxis='y2'))
            fig.add_trace(go.Scatter(x=mins['minute'], y=mins['viewers'], name='Concurrent viewers',
                                     mode='lines+markers', line=dict(color='#1f77b4', width=3)))
            fig.update_layout(title="Viewers vs chatters", xaxis_title="Minute of the check",
                              yaxis=dict(title='Viewers', rangemode='tozero'),
                              yaxis2=dict(title='Chatters', overlaying='y', side='right', rangemode='tozero', showgrid=False,
                                          tickformat=',d', dtick=max(1, int(np.ceil(float(mins['chatters'].max() or 1) / 5)))),
                              legend=legend_below())
            st.plotly_chart(fig, width="stretch")
        if m.get('viewer_jumps'):
            st.markdown("**Viewer jumps (25 % or more)**")
            st.dataframe(pd.DataFrame(m['viewer_jumps']), width="stretch", hide_index=True)

with tabs["Overview"]:
    span = max(1.0, float(end_eff) - float(start_s))
    k = st.columns(6)
    k[0].metric("Messages", f"{len(df_v):,}")
    k[1].metric("Unique authors", f"{df_v['author'].nunique():,}")
    k[2].metric("Avg / min", f"{len(df_v) / (span / 60):.1f}")
    k[3].metric("Channel staff & bots", f"{summary.get('staff_authors', 0)}",
                help="Owner, moderators and known chat bots: never counted as bot-like viewers.")
    k[4].metric("Bot-like viewer accounts", f"{summary.get('bot_like_authors', 0)}")
    k[5].metric("Bot-like share", f"{summary.get('bot_like_share_of_viewer_msgs', 0) * 100:.1f} %",
                help="Share of viewer messages from accounts with suspicion ≥ 50.")

    act, interval = make_activity(df_v, int(target_secs), int(max_intervals_cap), bool(auto_adjust))
    fig = px.line(pd.DataFrame({'x': x_for(act['sec'], unit), 'count': act['count']}), x='x', y='count',
                  title=f"Messages over time (interval={interval}s)")
    fig.update_traces(name="Messages per interval", showlegend=True, line=dict(color="#1f77b4", width=2))
    if unit == "H:MM":
        fig.update_traces(customdata=act['sec'].map(lambda s: format_hms(s, True)),
                          hovertemplate="Time: %{customdata}<br>Count: %{y}<extra></extra>")
    if not act.empty:
        edges = np.append(act['sec'].values - interval / 2.0, act['sec'].values[-1] + interval / 2.0)
        ad_counts, _ = np.histogram(df_v.loc[df_v['ad_flag'], 't_norm'].values, bins=edges)
        rate = pd.Series(ad_counts / act['count'].replace(0, np.nan).values * 100.0).fillna(0)
        fig.add_trace(go.Scatter(x=x_for(act['sec'], unit), y=rate, name='Ad / self‑promo %', mode='lines', yaxis='y2',
                                 line=dict(color="#ff7f0e", width=2), hovertemplate="share=%{y:.1f}%<extra></extra>"))
        fig.update_layout(yaxis2=dict(title='Ad / self‑promo %', overlaying='y', side='right', range=[0, 100],
                                      ticksuffix='%', showgrid=False))
    fig.update_layout(xaxis_title=x_title(unit), yaxis_title="Messages", legend=legend_below())
    st.plotly_chart(fig, width="stretch")
    ad_share = df_v['ad_flag'].mean() * 100 if len(df_v) else 0.0
    st.info(f"About {ad_share:.1f} % of chat messages contained words like ‘member’, ‘subscribe’, ‘join’, ‘donate’ or ‘promo code’.")

    if st.button("Prepare report (ZIP)"):
        top_rows = df_v['message_n'].value_counts() if show_all else df_v['message_n'].value_counts().head(int(top_limit))
        accounts_csv = auth.sort_values('suspicion', ascending=False).to_csv(index=False)
        html = (f"<!doctype html><html><head><meta charset='utf-8'><title>YTLSBAT report</title></head><body>"
                f"<h1>YTLSBAT report</h1><p>{meta.get('title') or ''}</p><p>Messages analysed: {len(df_v):,}</p>"
                f"<p>Time range: {format_hms(float(start_s))} – {format_hms(end_eff)} (interval={interval}s)</p>"
                f"<p>Bot-like share of viewer messages: {summary.get('bot_like_share_of_viewer_msgs', 0) * 100:.1f} %</p>"
                f"<p>Ad / self-promo share: {ad_share:.2f} %</p></body></html>")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('summary.html', html)
            zf.writestr('top_messages.csv', top_rows.rename_axis('message').reset_index(name='count').to_csv(index=False))
            zf.writestr('activity.csv', act.to_csv(index=False))
            zf.writestr('accounts.csv', accounts_csv)
        st.download_button("Download report (ZIP)", buf.getvalue(),
                           file_name=f"ytlsbat_report_{time.strftime('%Y%m%d_%H%M%S')}.zip", mime="application/zip")

with tabs["Accounts"]:
    a = auth.copy()
    a = a[(a['messages'] >= min_msgs_filter) & (a['suspicion'] >= min_susp)]
    a = a.sort_values(['suspicion', 'messages'], ascending=False)
    show = {'author': 'Author', 'author_class': 'Role', 'messages': 'Messages', 'suspicion': 'Suspicion (0–100)',
            'reasons': 'Why', 'account_created': 'Account created', 'subs': 'Subscribers'}
    cols = [c for c in show if c in a.columns and not (c in ('account_created', 'subs') and a[c].isna().all())]
    t = a[cols].rename(columns=show)
    t.insert(0, '#', np.arange(1, len(t) + 1))
    st.dataframe(t, width="stretch", hide_index=True,
                 column_config={'Suspicion (0–100)': st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d")})
    st.caption(f"Suspicion counts repeats, very short messages, fast or clockwork timing, tiny vocabulary, default avatar, "
               f"auto-generated name and account age; members and verified channels get points off. {SCORE_THRESHOLD}+ = bot-like. "
               "Owner, moderators and known chat bots (StreamElements, Nightbot, …) are shown with their Role and never counted as bot-like.")

    act_all, interval = make_activity(df_v, int(target_secs), int(max_intervals_cap), bool(auto_adjust))
    groups = [("Most likely organic", ~df_v['author'].isin(flagged_names | staff_names), "#1f77b4", None),
              (f"Bot-like (suspicion ≥ {flag_threshold})", df_v['author'].isin(flagged_names), "#d62728", None),
              ("Channel staff & chat bots", df_v['author'].isin(staff_names), "#8a8a8a", 'dot')]
    fig2 = go.Figure()
    for name, mask, color, dash in groups:
        act_g, _ = make_activity(df_v[mask], interval, int(max_intervals_cap), False)
        if not act_g.empty:
            fig2.add_trace(go.Scatter(x=x_for(act_g['sec'], unit), y=act_g['count'], name=name, mode='lines',
                                      line=dict(color=color, dash=dash)))
    fig2.update_layout(title="Organic vs automated (messages per interval)", xaxis_title=x_title(unit),
                       yaxis_title='Messages per interval', legend=legend_below())
    st.plotly_chart(fig2, width="stretch")

with tabs["Acting together"]:
    coord = coordination_summary(df, auth)
    c = coord['counts']
    k = st.columns(3)
    k[0].metric("Copy bursts", c['copy_bursts'], help="Same message from 4+ accounts within 20 s (short chants ignored).")
    k[1].metric("Synchronised groups", c['presence_groups'], help="5+ accounts with the same first and last minute (3+ minutes).")
    k[2].metric("Name families", c['name_families'], help="4+ handles built from one template.")
    if not coord['copy_bursts'].empty:
        st.markdown("**Same message from several accounts within seconds**")
        st.dataframe(coord['copy_bursts'], width="stretch", hide_index=True)
        st.caption("Fans chant together too. Look for promotional or generic lines repeated by accounts that otherwise never talk.")
    if not coord['synchronized_presence'].empty:
        st.markdown("**Accounts that start and stop chatting in the same minutes**")
        st.dataframe(coord['synchronized_presence'], width="stretch", hide_index=True)
    if not coord['name_families'].empty:
        st.markdown("**Handles built from one template**")
        st.dataframe(coord['name_families'], width="stretch", hide_index=True)
    if not any(c.values()):
        st.success("No accounts acting together were found.")

with tabs["Messages"]:
    find_q = st.text_input("Find in chat (keywords)", help="Comma separated, case-insensitive; uses current filters.")
    if find_q.strip():
        qws = [q.strip() for q in find_q.split(',') if q.strip()]
        found = df_v[df_v['message_n'].str.contains('|'.join(map(re.escape, qws)), case=False, regex=True, na=False)]
        st.dataframe(found['message_n'].value_counts().rename_axis('message').reset_index(name='count'),
                     width="stretch", hide_index=True)
    excl = st.multiselect("Exclude from ranking", options=['w', 'ww', 'www', 'yo', 'hi', '1', 'gg', 'me'], default=[])
    series = df_v['message_n'][~df_v['message_n'].isin(excl)]
    vc = series.value_counts()
    top = (vc if show_all else vc.head(int(top_limit))).rename_axis('message').reset_index(name='count')
    st.dataframe(top, width="stretch", hide_index=True)
    sel = st.selectbox("See who said a message", options=top['message'].tolist() if not top.empty else [])
    if sel:
        st.dataframe(df_v[df_v['message_n'] == sel]['author'].value_counts().rename_axis('author').reset_index(name='times'),
                     width="stretch", hide_index=True)

    st.markdown("---")
    wc_dark = st.checkbox("Dark background for word cloud", value=True)
    text = " ".join(df_v['message_n'].dropna().astype(str))
    if 0 < len(text) <= 2_000_000:
        wc = WordCloud(width=2200, height=1100, background_color='black' if wc_dark else 'white',
                       colormap='tab20').generate(text)
        img = Image.fromarray(wc.to_array())
        st.image(img, width="stretch")
        png = io.BytesIO()
        img.save(png, format='PNG')
        st.download_button("Download word cloud (PNG)", png.getvalue(), file_name="wordcloud.png", mime="image/png")

with tabs["History"]:
    from ytlsbat.store import list_checks, recurring_accounts
    try:
        rows = list_checks(limit=50)
    except Exception as e:  # unwritable cache dir etc.
        rows = []
        st.warning(f"Local database not available: {e}")
    if rows:
        hist = pd.DataFrame([{'#': r['id'], 'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(r['started'] or 0)),
                              'kind': r['kind'], 'title': r['title'],
                              'avg viewers': r['metrics'].get('avg_viewers'),
                              'chatters / 1k viewers': r['metrics'].get('chatters_per_1000_viewers'),
                              'bot-like share': r['metrics'].get('bot_like_share_of_viewer_msgs')} for r in rows])
        st.dataframe(hist, width="stretch", hide_index=True)
        rec = recurring_accounts(min_streams=3, min_channels=2)
        st.markdown("**Accounts seen chatting in 3+ stored streams across 2+ channels**")
        if rec:
            st.dataframe(pd.DataFrame(rec).drop(columns=['stream_channels']), width="stretch", hide_index=True)
        else:
            st.caption("None yet. Every audit and live check is remembered; recurring accounts appear here over time.")
    else:
        st.caption("No stored checks yet. Audits and live checks are saved automatically.")

st.markdown("<hr style='opacity:.2'><div class='ytl-footer'>YTLSBAT · evidence to look closer, not proof on its own</div>",
            unsafe_allow_html=True)
