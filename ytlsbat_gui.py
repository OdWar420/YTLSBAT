# ytlbat_gui.py — YouTube Livestream Bot Activity Tracker
# Find‑in‑chat, report button toggles, clearer tooltips, footer polish. English‑only UI.
#
# Run:  streamlit run ytlsbat_gui.py

import io
import re
import zipfile
import logging
import time
from datetime import timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from wordcloud import WordCloud
from PIL import Image

# ---------------------------
# App config & minimal CSS
# ---------------------------
st.set_page_config(page_title="YT Live Chat Analyzer", layout="wide")
# --- session defaults (run before any inputs) ---
if "min_msgs_filter" not in st.session_state:
    st.session_state["min_msgs_filter"] = 0
if "min_msgs_autoset" not in st.session_state:
    st.session_state["min_msgs_autoset"] = False
if "authors_loaded" not in st.session_state:
    st.session_state["authors_loaded"] = False

# If authors were loaded earlier and we haven't auto-bumped yet, bump to 2 now
if st.session_state["authors_loaded"] and not st.session_state["min_msgs_autoset"]:
    if st.session_state["min_msgs_filter"] == 0:
        st.session_state["min_msgs_filter"] = 2
    st.session_state["min_msgs_autoset"] = True
# --- end session defaults ---

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
log = logging.getLogger("ytla")

st.markdown(
    """
    <style>
      /* Bigger KPI labels */
      div[data-testid="stMetricLabel"] > span { font-size: 1.05rem; font-weight: 700; }
      /* Center + bold table headers */
      .stDataFrame thead th { text-align: center !important; font-weight: 700 !important; }
      .stDataFrame thead tr th div { justify-content: center; }
      /* Footer emojis larger */
      .odwar-emojis { font-size: 2.8rem; line-height: 1; }
      .odwar-footer { color: #BBC; }
    </style>
    """,
    unsafe_allow_html=True,
)
# --- session defaults (must run before the sidebar inputs use these keys) ---
if "min_msgs_filter" not in st.session_state:
    st.session_state["min_msgs_filter"] = 0
if "min_msgs_autoset" not in st.session_state:
    st.session_state["min_msgs_autoset"] = False
if "authors_loaded" not in st.session_state:
    st.session_state["authors_loaded"] = False

# If authors were loaded in a previous run and we haven’t auto-bumped yet,
# bump to 2 now (this happens before the number input is created)
if st.session_state["authors_loaded"] and not st.session_state["min_msgs_autoset"]:
    if st.session_state["min_msgs_filter"] == 0:
        st.session_state["min_msgs_filter"] = 2
    st.session_state["min_msgs_autoset"] = True
# --- end session defaults ---

# Session-state log buffer
if "log_text" not in st.session_state:
    st.session_state.log_text = ""
log_box = st.empty()

def ui_log(msg: str):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"{ts} - {msg}"
    st.session_state.log_text += ("" if not st.session_state.log_text else "\n") + line
    tail = "\n".join(st.session_state.log_text.splitlines()[-14:]) or " "
    log_box.code(tail, language="text")
    log.info(msg)

# ---------------------------
# Helpers
# ---------------------------

def normalize_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    """Create df['t_norm'] in seconds since start, from df['timestamp'] (various units)."""
    if 't_norm' in df.columns:
        return df
    if 'timestamp' not in df.columns:
        raise ValueError("CSV must contain a 'timestamp' column")

    s = pd.to_numeric(df['timestamp'], errors='coerce')
    if s.notna().sum() == 0:
        ts = pd.to_datetime(df['timestamp'], errors='coerce')
        base = ts.min()
        df['t_norm'] = (ts - base).dt.total_seconds()
        ui_log("Parsed datetime timestamps; normalized to seconds")
        return df

    s = s.fillna(s.min())
    if s.max() > 1e12:
        df['t_norm'] = (s - s.min()) / 1e6; ui_log("Normalization: microseconds → seconds")
    elif s.max() > 1e9:
        df['t_norm'] = (s - s.min()) / 1e3; ui_log("Normalization: milliseconds → seconds")
    elif s.max() < 24*60 and s.mean() < 60 and s.std() < 120:
        df['t_norm'] = s * 60.0; ui_log("Normalization: minutes → seconds")
    else:
        df['t_norm'] = s - s.min(); ui_log("Normalization: seconds (start=0)")
    return df


def collapse_stretch(text: str) -> str:
    return re.sub(r'(.)\1{2,}', r'\1\1', str(text))


def format_hms(seconds: float, drop_seconds: bool = False) -> str:
    if seconds < 0 or not np.isfinite(seconds):
        return "0:00:00"
    s = int(seconds)
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    out = f"{h}:{m:02d}:{sec:02d}"
    return out if not drop_seconds else out[:-3]


def make_activity(df: pd.DataFrame, target_secs: int, max_intervals: int, auto_adjust: bool) -> tuple[pd.DataFrame, int]:
    """Return (activity_df with sec,count), actual_interval_secs used. Safe for empty df."""
    if df.empty or df['t_norm'].isna().all():
        return pd.DataFrame({"sec": [], "count": []}), max(1, int(target_secs))
    span = float((df['t_norm'].max() - df['t_norm'].min()))
    span = 1.0 if (not np.isfinite(span) or span <= 0) else span
    win = max(1, int(target_secs))
    if auto_adjust:
        while span / win > max_intervals:
            win *= 2
    start = float(df['t_norm'].min())
    stop = float(df['t_norm'].max()) + win
    edges = np.arange(start, stop, win, dtype=float)
    if edges.size < 2:
        edges = np.array([start, start + win], dtype=float)
    counts, _ = np.histogram(df['t_norm'].values, bins=edges)
    mids = (edges[:-1] + edges[1:]) / 2.0
    act = pd.DataFrame({"sec": mids, "count": counts})
    return act, win

def build_time_strings(sec_series: pd.Series, unit: str) -> pd.Series:
    """Return human friendly time strings for hover. Supports H:MM only."""
    if unit == "H:MM":
        return sec_series.apply(lambda s: format_hms(s, drop_seconds=True))  # H:MM
    else:
        return sec_series.astype(str)  # not used for Seconds/Minutes/Hours


def build_plotly_timechart(act: pd.DataFrame, unit: str, title: str) -> go.Figure:
    # Compute x for axis math
    if unit == "Seconds":
        x = act["sec"]
        x_title = "Seconds since start"
    elif unit == "Minutes":
        x = act["sec"] / 60.0
        x_title = "Minutes since start"
    elif unit == "Hours":
        x = act["sec"] / 3600.0
        x_title = "Hours since start"
    elif unit == "H:MM":
        x = act["sec"]
        x_title = "H:MM since start"
    else:
        raise ValueError(f"Unsupported unit: {unit}")

    base_df = pd.DataFrame({"x": x, "count": act["count"]})

    fig = px.line(base_df, x="x", y="count", title=title)
    fig.update_traces(
        name="Messages per interval",
        showlegend=True,
        line=dict(color="#1f77b4", width=2)
    )

    # Optional nicer hover for H:MM only
    if unit == "H:MM":
        hover = build_time_strings(act["sec"], unit)
        fig.update_traces(
            hovertemplate="Time: %{customdata}<br>Count: %{y}<extra></extra>",
            customdata=hover
        )

    fig.update_layout(xaxis_title=x_title, yaxis_title="Messages",
                      legend=dict(orientation='h', yanchor='top', y=-0.22, xanchor='left', x=0))
    return fig

    # Human tick labels for all non‑Seconds modes (Minutes/Hours/H:MM/H:MM:SS)
    if unit != "Seconds" and not act.empty:
        try:
            n = min(10, max(2, len(act)))
            idx = np.linspace(0, len(act)-1, num=n).astype(int)
            tickvals = x.iloc[idx]
            ticktext = build_time_strings(act['sec'].iloc[idx], unit).tolist()
            fig.update_xaxes(tickmode='array', tickvals=tickvals, ticktext=ticktext)
        except Exception:
            pass

    # Clamp to data range
    if not act.empty:
        if unit == "Seconds":
            xr = [float(act['sec'].min()), float(act['sec'].max())]
        elif unit == "Minutes":
            xr = [float(act['sec'].min())/60.0, float(act['sec'].max())/60.0]
        elif unit == "Hours":
            xr = [float(act['sec'].min())/3600.0, float(act['sec'].max())/3600.0]
        else:
            xr = [float(act['sec'].min()), float(act['sec'].max())]
        if xr[0] != xr[1]:
            fig.update_xaxes(range=xr)

    # Friendly hover for people (always show human time)
    if not act.empty:
        human = build_time_strings(act['sec'], unit)
        if unit == "Seconds":
            fig.update_traces(customdata=np.stack([human, act['sec']], axis=1),
                              hovertemplate="time=%{customdata[0]} (%{customdata[1]:.0f}s)<br>messages=%{y}<extra></extra>")
        else:
            fig.update_traces(customdata=human,
                              hovertemplate="time=%{customdata}<br>messages=%{y}<extra></extra>")

    fig.update_layout(xaxis_title=x_title, yaxis_title='Messages per interval',
                      margin=dict(t=40, r=10, b=40, l=60), legend=dict(orientation='h'))
    return fig


# ---------------------------
# Sidebar controls (plain language)
# ---------------------------

st.sidebar.markdown(
    "<h1 style='text-align:center; font-size:44px; font-weight:bold;'>Settings</h1>",
    unsafe_allow_html=True
)

lowercase = st.sidebar.checkbox("Normalize case (a→A)", value=True, help="Treat ‘Hi’ and ‘hi’ as the same.")
stretch   = st.sidebar.checkbox("Collapse repeated letters", value=True, help="Turns ‘YOOOO’ into ‘YOO’.")

c1, c2 = st.sidebar.columns(2)
with c1:
    target_secs = st.number_input(
        "Time interval (seconds)", min_value=1, value=60, step=1,
        help="Each point on the chart summarizes this many seconds of chat. The bigger the interval, the smoother the graph."
    )
with c2:
    max_intervals_cap = st.number_input(
        "Maximum intervals", min_value=50, value=5000, step=50,
        help="To keep the chart fast, we limit how many intervals can be shown. If it would exceed this number, Auto‑fit widens each interval automatically."
    )

auto_adjust = st.sidebar.checkbox(
    "Auto‑fit intervals for speed", value=True,
    help="Keeps the interval count under the maximum by widening intervals automatically so the chart stays responsive."
)
unit = st.sidebar.radio("Time unit", ["Seconds", "Minutes", "Hours", "H:MM"], index=1)

start_s = st.sidebar.number_input("Start time (sec)", min_value=0, value=0, step=1)
end_s   = st.sidebar.number_input("End time (sec, -1 = end)", min_value=-1, value=-1, step=1)

# Top messages: slider + Show all
col_tm1, col_tm2 = st.sidebar.columns([3,1])
with col_tm1:
    top_limit = st.sidebar.slider("Top messages to show", 10, 1000, 200)
with col_tm2:
    show_all = st.sidebar.checkbox("All", value=False, help="Show all unique messages (ignores the slider).")

st.sidebar.markdown("---")
st.sidebar.subheader("Message filters")
inc_kw = st.sidebar.text_input("Include keywords", help="Use comma to separate multiple words (optional). Leave empty to keep all.")
exc_kw = st.sidebar.text_input("Exclude keywords", help="Use comma to separate multiple words (optional).")
adv_on = st.sidebar.checkbox("Advanced patterns (optional)", value=False, help="Special matching syntax for power users. Leave off if unsure.")
adv_inc = st.sidebar.text_input("Advanced include pattern", value="" if not adv_on else "",
                                help="Advanced matching using special syntax. Used only if not empty.")
adv_exc = st.sidebar.text_input("Advanced exclude pattern", value="" if not adv_on else "",
                                help="Advanced matching using special syntax. Used only if not empty.")

st.sidebar.markdown("---")
show_auth_panel = st.sidebar.checkbox("Show author details (authors.csv)", True, help="Upload authors.csv to unlock the author analytics panel.")
min_msgs_filter = st.sidebar.number_input(
    "Minimum messages per author",
    min_value=0, max_value=1000,
    # value=st.session_state["min_msgs_filter"],  # commented out to avoid Streamlit warning about default plus Session State set
    key="min_msgs_filter"
)

min_bot_filter  = st.sidebar.number_input("Minimum suspicion score", 0.0, 10.0, 0.0, step=0.1,
                                          help="0–10. 0 = include everyone. Raise this to focus on more bot‑like accounts.")

st.sidebar.markdown("---")
if st.sidebar.button("Start over"):
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    # st.experimental_rerun()  # removed in modern Streamlit
    st.rerun()
# ---------------------------
# File uploads
# ---------------------------
st.title("YouTube Livestream Bot Activity Tracker – by OdWar")

st.markdown("<h3 style='font-size:20px; font-weight:bold;'>Upload chat.csv</h3>", unsafe_allow_html=True)
up_chat = st.file_uploader("Upload chat.csv", type=["csv"], key="chat_csv", label_visibility="collapsed")

st.markdown("<h3 style='font-size:20px; font-weight:bold;'>Upload authors.csv (optional but recommended)</h3>", unsafe_allow_html=True)
up_auth = st.file_uploader("Upload authors.csv (optional but recommended)", type=["csv"], key="authors_csv", label_visibility="collapsed")

# Mark that authors.csv is loaded, then rerun (the bump happens before the sidebar inputs)
if up_auth is not None and not st.session_state["authors_loaded"]:
    st.session_state["authors_loaded"] = True
    # st.experimental_rerun()  # removed in modern Streamlit
    st.rerun()
if up_chat is None:
    st.info("Upload a chat.csv exported by YTLSBAT.py to begin.")
    ui_log("Waiting for chat.csv upload…")
    st.stop()

# ---------------------------
# Load & preprocess chat
# ---------------------------
ui_log("Reading chat.csv…")
df = pd.read_csv(up_chat)
ui_log(f"Loaded {len(df)} rows with columns: {list(df.columns)}")

if 'message' not in df.columns or 'author' not in df.columns:
    st.error("chat.csv must contain 'message' and 'author' columns.")
    st.stop()

msgs = df['message'].astype(str)
if lowercase: msgs = msgs.str.casefold()
if stretch:   msgs = msgs.apply(collapse_stretch)
df['message_n'] = msgs

df = normalize_timestamps(df)
end_s_eff = float(df['t_norm'].max()) if end_s < 0 else min(float(df['t_norm'].max()), float(end_s))
mask = (df['t_norm'] >= float(start_s)) & (df['t_norm'] <= end_s_eff)
df_v = df.loc[mask].copy()
ui_log(f"Time normalized and bounded: {start_s}–{end_s_eff:.3f} sec (kept {len(df_v)} rows)")

# Message filters
if inc_kw.strip():
    kws = [k.strip() for k in inc_kw.split(',') if k.strip()]
    rx = re.compile('|'.join(map(re.escape, kws)), re.IGNORECASE)
    df_v = df_v[df_v['message_n'].str.contains(rx, na=False)]
    ui_log(f"Include keywords: {kws} → {len(df_v)} rows left")
if exc_kw.strip():
    kws = [k.strip() for k in exc_kw.split(',') if k.strip()]
    rx = re.compile('|'.join(map(re.escape, kws)), re.IGNORECASE)
    df_v = df_v[~df_v['message_n'].str.contains(rx, na=False)]
    ui_log(f"Exclude keywords: {kws} → {len(df_v)} rows left")

if adv_inc.strip():
    try:
        df_v = df_v[df_v['message_n'].str.contains(adv_inc, flags=re.IGNORECASE, regex=True, na=False)]
        ui_log(f"Advanced include applied → {len(df_v)} rows left")
    except re.error as e:
        st.warning(f"Advanced include pattern error: {e}")
if adv_exc.strip():
    try:
        df_v = df_v[~df_v['message_n'].str.contains(adv_exc, flags=re.IGNORECASE, regex=True, na=False)]
        ui_log(f"Advanced exclude applied → {len(df_v)} rows left")
    except re.error as e:
        st.warning(f"Advanced exclude pattern error: {e}")

if df_v.empty:
    st.warning("No messages left after filters. Clear filters or widen time interval.")

# ---------------------------
# KPI strip
# ---------------------------
col1, col2, col3, col4, col5, col6 = st.columns(6)
span = max(1.0, float(end_s_eff) - float(start_s))
col1.metric("Messages", f"{len(df_v):,}")
col2.metric("Unique authors", f"{df_v['author'].nunique():,}")
col3.metric("Avg / sec",  f"{(len(df_v)/span):.3f}")
col4.metric("Avg / min",  f"{(len(df_v)/(span/60)):.2f}")
col5.metric("Avg / 10 min", f"{(len(df_v)/(span/600)):.2f}")
col6.metric("Avg / hour", f"{(len(df_v)/(span/3600)):.2f}")

# ---------------------------
# Activity chart + Ad/self‑promo overlay
# ---------------------------
with st.container():
    act, actual_interval = make_activity(df_v, int(target_secs), int(max_intervals_cap), bool(auto_adjust))
    fig = build_plotly_timechart(act, unit, title=f"Messages over time (interval={actual_interval}s)")

    # Ad/self‑promo overlay (% in interval)
    promo_rx = re.compile(r"\b(member|subscribe|sub|join|donate|sponsor|promo|discount|code|merch|like\s+and\s+subscribe)\b", re.IGNORECASE)
    df_v['ad_flag'] = df_v['message_n'].apply(lambda m: bool(promo_rx.search(m)))

    if not act.empty:
        # Use exactly the same interval edges as the main chart, so the share can never exceed 100 %
        edges = np.append(act['sec'].values - actual_interval / 2.0, act['sec'].values[-1] + actual_interval / 2.0)
        if edges.size >= 2 and np.isfinite(edges).all():
            ad_counts, _ = np.histogram(df_v.loc[df_v['ad_flag'], 't_norm'].values, bins=edges)
            rate = pd.Series(ad_counts / act['count'].replace(0, np.nan).values * 100.0).fillna(0)

            # X for overlay
            if unit == "Seconds":
                x_vals = act['sec']
            elif unit == "Minutes":
                x_vals = act['sec'] / 60.0
            elif unit == "Hours":
                x_vals = act['sec'] / 3600.0
            else:
                x_vals = act['sec']

            fig.add_trace(go.Scatter(
                x=x_vals, y=rate, name='Ad / self‑promo %', mode='lines', yaxis='y2', line=dict(color="#ff7f0e", width=2),
                hovertemplate="share=%{y:.1f}%<extra></extra>"
            ))
            fig.update_layout(yaxis2=dict(title='Ad / self‑promo %', overlaying='y', side='right', range=[0, 100], ticksuffix='%', showgrid=False))

    st.plotly_chart(fig, width="stretch")

# ---------------------------
# Top Messages, Find‑in‑chat & who‑said‑it
# ---------------------------
with st.container():
    st.subheader("Top Messages")
    st.caption("The list reflects your current filters.")

    # Find in chat (simple keywords, comma‑separated)
    find_q = st.text_input("Find in chat (keywords)", help="Type one or more words, separated by comma. Case‑insensitive. Uses current filters and time range.")
    if find_q.strip():
        qws = [q.strip() for q in find_q.split(',') if q.strip()]
        rx = re.compile('|'.join(map(re.escape, qws)), re.IGNORECASE)
        found = df_v[df_v['message_n'].str.contains(rx, na=False)]['message_n'].value_counts().reset_index()
        found.columns = ['message', 'count']
        st.dataframe(found, width="stretch", hide_index=True)

    common_trivial = ['w', 'ww', 'www', 'yo', 'hi', '1', 'gg', 'me']
    exclude_sel = st.multiselect("Exclude these from ranking (optional)", options=common_trivial, default=[])
    custom_excl  = st.text_input("Custom exclusions (comma‑separated)")
    exclude_set = set(exclude_sel)
    if custom_excl.strip():
        exclude_set.update([s.strip() for s in custom_excl.split(',') if s.strip()])

    series = df_v['message_n']
    if exclude_set:
        series = series[~series.isin(list(exclude_set))]

    vc = series.value_counts()
    if not show_all:
        vc = vc.head(int(top_limit))
    top = vc.reset_index(); top.columns = ['message','count']
    top.index = np.arange(1, len(top)+1)
    st.dataframe(top, width="stretch", hide_index=True)

    sel_msg = st.selectbox("See who said a message", options=top['message'].tolist() if not top.empty else [])
    if sel_msg:
        breakdown = df_v[df_v['message_n'] == sel_msg]['author'].value_counts().reset_index()
        breakdown.columns = ['author', 'times']
        breakdown.index = np.arange(1, len(breakdown) + 1)
        st.caption(f"Message: {sel_msg}")
        st.dataframe(breakdown, width="stretch", hide_index=True)

# ---------------------------
# Author analytics (when authors.csv present)
# ---------------------------
if show_auth_panel and up_auth is not None:
    st.markdown("---")
    st.subheader("Author analytics (from authors.csv)")
    auth = pd.read_csv(up_auth)

    for c in ['author', 'author_channel_id']:
        if c not in auth.columns:
            auth[c] = ''

    # Approximate bot_score if missing
    if 'bot_score' not in auth.columns:
        m = auth.get('messages', pd.Series([0]*len(auth)))
        rep = auth.get('repetition_ratio', pd.Series([0.0]*len(auth)))
        avg_len = auth.get('avg_len', pd.Series([0.0]*len(auth)))
        avg_gap = auth.get('avg_gap_s', pd.Series([np.nan]*len(auth)))
        s = np.minimum(m/50.0, 2.0) + rep*3.0 + (avg_len <= 8).astype(float) + (~avg_gap.isna() & (avg_gap < 12)).astype(float)
        auth['bot_score'] = s.astype(float)

    # Friendly names
    rename_map = {
        'author': 'Author',
        'author_channel_id': 'Author channel id',
        'messages': 'Messages',
        'avg_gap_s': 'Typical gap (sec)',
        'avg_len': 'Avg length (chars)',
        'repetition_ratio': 'Repeat share',
        'msg_entropy': 'Vocab variety',
        'bot_score': 'Suspicion score (0–10)',
        'subs': 'Subscribers',
        'video_count': 'Video count',
    }
    cols_existing = [c for c in rename_map if c in auth.columns]
    auth = auth.rename(columns={c: rename_map[c] for c in cols_existing})

    # Drop always‑empty cols
    for c in ['Subscribers', 'Video count']:
        if c in auth.columns and auth[c].isna().all():
            auth = auth.drop(columns=[c])

    filt = (auth.get('Messages', pd.Series([0]*len(auth))) >= min_msgs_filter) & (auth.get('Suspicion score (0–10)', pd.Series([0.0]*len(auth))) >= min_bot_filter)
    auth_f = auth[filt].copy().sort_values(['Suspicion score (0–10)','Messages'], ascending=False)
    auth_f.insert(0, '#', np.arange(1, len(auth_f)+1))

    st.dataframe(auth_f, width="stretch", hide_index=True)

    # Visible explainer
    st.markdown("**How we estimate the suspicion score**\n\n- Frequent short repeats\n- Very fast timing between their messages\n- Low vocabulary variety\n\nHigher score means more likely to be automated.")

    # Overlay: organic vs automated
    try:
        sus_ids = set(auth_f.get('Author channel id', pd.Series([], dtype=str)).dropna().astype(str))
        sus_names = set(auth_f.get('Author', pd.Series([], dtype=str)).dropna().astype(str))
        is_susp = df_v.apply(lambda r: (str(r.get('author_channel_id','')) in sus_ids) or (str(r.get('author','')) in sus_names), axis=1)
        df_s = df_v[is_susp]
        df_o = df_v[~is_susp]
        act_s, _ = make_activity(df_s, actual_interval, max_intervals_cap, False)
        act_o, _ = make_activity(df_o, actual_interval, max_intervals_cap, False)

        if not act_s.empty or not act_o.empty:
            if unit == "Seconds":
                x_s = act_s['sec']; x_o = act_o['sec']
            elif unit == "Minutes":
                x_s = act_s['sec']/60.0; x_o = act_o['sec']/60.0
            elif unit == "Hours":
                x_s = act_s['sec']/3600.0; x_o = act_o['sec']/3600.0
            else:
                x_s = act_s['sec']; x_o = act_o['sec']

            fig2 = go.Figure()
            if not act_o.empty:
                fig2.add_trace(go.Scatter(x=x_o, y=act_o['count'], name='Most likely organic authors', mode='lines', line=dict(color="#1f77b4")))
            if not act_s.empty:
                fig2.add_trace(go.Scatter(x=x_s, y=act_s['count'], name='Most likely automated/bot farms', mode='lines', line=dict(color="#d62728")))
            fig2.update_layout(title="Organic vs automated (messages per interval)", xaxis_title=unit, yaxis_title='Messages per interval', legend=dict(orientation='h', yanchor='top', y=-0.22, xanchor='left', x=0))
            st.plotly_chart(fig2, width="stretch")
    except Exception as e:
        st.warning(f"Could not build overlay: {e}")

# ---------------------------
# Insights
# ---------------------------
with st.container():
    st.subheader("Insights")
    total_msgs = len(df_v)
    ad_hits = int(df_v.get('ad_flag', pd.Series([False]*len(df_v))).sum())
    ad_share = (ad_hits / max(1, total_msgs)) * 100
    st.info(f"About {ad_share:.2f}% of chat messages contained words like ‘member’, ‘subscribe’, ‘join’, ‘donate’, or ‘promo code’. Use together with the chart and author analytics.")

# ---------------------------
# Report ZIP (derived artifacts only) — toggle buttons
# ---------------------------
with st.container():
    st.markdown("---")
    st.subheader("Save Report")

    if 'report_ready' not in st.session_state:
        st.session_state.report_ready = False
        st.session_state.report_bytes = None
        st.session_state.report_name = None

    if not st.session_state.report_ready:
        if st.button("Prepare report (ZIP)"):
            ui_log("Preparing ZIP report…")
            top_rows = (df_v['message_n'].value_counts() if show_all else df_v['message_n'].value_counts().head(int(top_limit)))
            top_csv = top_rows.rename_axis('message').reset_index(name='count').to_csv(index=False)
            act_df, _ = make_activity(df_v, int(target_secs), int(max_intervals_cap), bool(auto_adjust))
            act_csv = act_df.to_csv(index=False)
            patterns_html = f"<p>Include keywords: {inc_kw or '(none)'}<br>Exclude keywords: {exc_kw or '(none)'}<br>Advanced include: {adv_inc or '(none)'}<br>Advanced exclude: {adv_exc or '(none)'}<br>Unit: {unit}</p>"
            html = f"""
<!doctype html><html><head><meta charset='utf-8'><title>YTLA Report</title></head><body>
<h1>YTLA Report</h1>
<p>Rows analyzed: {len(df_v):,}</p>
<p>Time range: {format_hms(float(start_s))} – {format_hms(float(end_s_eff))} (interval={actual_interval}s)</p>
<p>Ad/self‑promo share: {ad_share:.2f}%</p>
{patterns_html}
</body></html>
"""
            zip_buf = io.BytesIO()
            with zipfile.ZipFile(zip_buf, 'w') as zf:
                zf.writestr('summary.html', html)
                zf.writestr('top_messages.csv', top_csv)
                zf.writestr('activity.csv', act_csv)
            zip_buf.seek(0)
            ts_name = time.strftime('%Y%m%d_%H%M%S')
            st.session_state.report_bytes = zip_buf.getvalue()
            st.session_state.report_name = f"ytla_report_{ts_name}.zip"
            st.session_state.report_ready = True
    else:
        clicked = st.download_button(
            "Download report (ZIP)", st.session_state.report_bytes,
            file_name=st.session_state.report_name, mime="application/zip"
        )
        if clicked:
            # Reset to allow building a new one
            st.session_state.report_ready = False
            st.session_state.report_bytes = None
            st.session_state.report_name = None

# ---------------------------
# Word Cloud (bottom) — dark toggle only; PNG stays full‑res; scales with layout
# ---------------------------
with st.container():
    st.markdown("---")
    st.subheader("Word Cloud")
    wc_dark = st.checkbox("Dark background for word cloud", value=True)

    text_series = df_v['message_n'].dropna().astype(str)
    total_chars = int(text_series.str.len().sum())
    if total_chars > 2_000_000:
        st.info("Word cloud skipped because the text is very large.")
    else:
        bg = 'black' if wc_dark else 'white'
        wc = WordCloud(width=2200, height=1100, background_color=bg, colormap='tab20').generate(" ".join(text_series))
        img = Image.fromarray(wc.to_array())
        st.image(img, width="stretch")
        buf_png = io.BytesIO(); img.save(buf_png, format='PNG'); buf_png.seek(0)
        st.download_button("Download word cloud (PNG)", buf_png.getvalue(), file_name="wordcloud.png", mime="image/png")

# ---------------------------
# Footer
# ---------------------------
st.markdown("<hr style='opacity:.2'>", unsafe_allow_html=True)
st.markdown("<div class='odwar-footer' style='text-align:center; font-weight:700; font-style:italic; color:#4d4d4d;'>Spot the clue, file the proof, report the fraud, and make the community shine.</div>",unsafe_allow_html=True)
st.markdown("<div class='odwar-footer odwar-emojis' style='text-align:center;'>🕵️‍♂️➡️👀➡️📂➡️📝➡️💰➡️🚫🎥😈➡️🌟</div>", unsafe_allow_html=True)
st.markdown("<div class='odwar-footer' style='text-align:center; font-weight:700; color:#4d4d4d;'>YouTube Livestream Bot Activity Tracker – by OdWar</div>", unsafe_allow_html=True)
