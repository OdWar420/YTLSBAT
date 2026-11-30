<p align="center">
  <img src="media/ytlsbat-banner.png" alt="YTLSBAT, YouTube Livestream Bot Audit: was that livestream chat people, or scripts? Read the replay and find out." width="100%">
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="yt-dlp" src="https://img.shields.io/badge/chat%20via-yt--dlp-d9aa55?style=for-the-badge&logo=youtube&logoColor=white">
  <img alt="Streamlit GUI" src="https://img.shields.io/badge/GUI-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white">
  <img alt="Windows, Linux, macOS" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux%20%7C%20macOS-17130d?style=for-the-badge">
  <img alt="No API key needed" src="https://img.shields.io/badge/API%20key-optional-00d4ff?style=for-the-badge">
</p>

<p align="center">
  <img src="media/demo.gif" alt="The YTLSBAT GUI on a real 7-hour replay: messages over time with ad share, organic versus automated accounts, author analytics, top messages and a word cloud" width="100%"><br>
  <sub><i>The real GUI on a real 7-hour gaming stream replay (3,602 messages). Viewer names are replaced with <code>@viewer_NNN</code> and the channel is not named.</i></sub>
</p>

<p align="center"><b>Bought views look fine on a counter.<br>The chat is where the scripts give themselves away.</b></p>

YTLSBAT downloads the chat replay of a finished YouTube livestream, measures every author (how often, how fast,
how repetitive, how varied), and shows you when the chat was people talking and when it was accounts posting
the same two characters every ten seconds. It runs on your own PC, needs no login, and needs no API key unless
you want subscriber counts for the authors.

| | |
|---|---|
| 🧭 **Fits your need?** | [Is this for you](#is-this-for-you) |
| ⚡ **Install** | `pip install "ytlsbat[gui] @ git+https://github.com/OdWar420/YTLSBAT"` (or `pip install -r requirements.txt`, see [Windows quick start](#windows--cmd-quick-start)) |
| 🔎 **Run** | `ytlsbat audit "<replay URL>" --out out`, then `ytlsbat gui` (the old `python YTLSBAT.py --url ...` and `streamlit run ytlsbat_gui.py` still work) |
| 📡 **Live check** | `ytlsbat check "<live URL>" --minutes 15`: viewer count and chat side by side, chatters per 1,000 viewers (no API key) |
| 🖼️ **See it** | [Screenshots](#screenshots) |
| 🗺️ **Status** | [Honest status](#honest-status) |

> **Not affiliated with YouTube or Google.** YTLSBAT reads public chat replays the same way your browser does
> (through [yt-dlp](https://github.com/yt-dlp/yt-dlp)). The suspicion score is a heuristic, not proof:
> use it to look closer, never to accuse someone on its own. See [Privacy & Ethics](#privacy--ethics).

<p align="center">
  <img src="media/numbers.png" alt="One real replay: 3,602 chat messages read from a 7-hour replay with 446 authors, 11 seconds to fetch and analyse, 12 percent ad or self-promo, 36 percent from 30 bot-like accounts including the channel's own chat bot, 0 API units needed" width="100%">
  <br><sub>One real replay, measured 2026-11-30 with the CLI and GUI in this repo. The 36 % includes the channel's own moderation bot, which the score rightly flags as automated.</sub>
</p>

## Is this for you?

- [ ] You want to know whether a **finished** livestream's chat was real people or padded with scripted accounts
  (the chat replay only exists after the stream has ended).
- [ ] You are a **sponsor, agency or streamer** who wants numbers to go with a gut feeling, or a moderator
  who wants to see when the spam waves hit.
- [ ] You can run **Python 3.11+** and a couple of commands in a terminal (Windows steps below).
- [ ] *(Optional)* a free **YouTube Data API key** if you also want subscriber and video counts per author.

## What it does

<p align="center"><img src="media/built.png" alt="Chat replay, activity over time, suspicion score, ad and promo share, organic versus automated, who said it, word cloud, reports" width="100%"></p>

| | |
|---|---|
| **CLI** (`YTLSBAT.py`) | fetches metadata and the full chat replay, writes `chat.csv`, `authors.csv`, `timeseries.csv` and a static `report.html` |
| **GUI** (`ytlsbat_gui.py`) | upload the CSVs and explore: time range, interval, keyword filters, suspicion threshold, ZIP report |
| **Suspicion score** | 0 to 10; rises with many messages, high repeat share, very short messages and gaps under 12 s |
| **Ad / self-promo share** | share of messages per interval with words like *member, subscribe, join, donate, promo code* |
| **Quota-safe enrichment** | optional subscriber and video counts, 50 channels per API unit, hard ceiling, dry-run, stops cleanly on quota errors |

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="media/gui-activity.png" alt="Messages over time in 5-minute intervals with the ad / self-promo share as a second line"><br><sub><b>Messages over time.</b> Volume in blue, ad / self-promo share in orange.</sub></td>
    <td width="50%"><img src="media/gui-organic-vs-automated.png" alt="Organic versus automated: two lines, likely people in blue and likely bots in red"><br><sub><b>Organic vs automated.</b> The opening spike was mostly bot-like accounts.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="media/gui-authors.png" alt="Author analytics table sorted by suspicion score"><br><sub><b>Author analytics.</b> Top account: 113 messages, average 1.8 characters, 81 % repeats.</sub></td>
    <td width="50%"><img src="media/gui-top-messages.png" alt="Top messages table: the most repeated chat lines and their counts"><br><sub><b>Top messages.</b> Pick any line and see who said it.</sub></td>
  </tr>
  <tr>
    <td colspan="2"><img src="media/gui-wordcloud.png" alt="Word cloud of the whole chat replay" width="100%"><br><sub><b>Word cloud.</b> Promo lines dominate this replay.</sub></td>
  </tr>
</table>

## Honest status

- **Works today (verified 2026-11-30)** on a real replay with yt-dlp 2026.11.23, pandas 3.1, Streamlit 1.67, Python 3.13.
- The chat download used to rely on `chat-downloader`, which stopped working against current YouTube;
  it now uses yt-dlp's `live_chat` track. YouTube changes often: if downloads break, run `pip install -U yt-dlp` first.
- Only **finished** streams with a chat replay work. Live and upcoming streams are refused with a clear message.
- The suspicion score is a simple, transparent heuristic. Channel bots (StreamElements, Nightbot) score high too,
  because they *are* automated; judge the rest with the charts and the who-said-it view.
- API enrichment (subscriber and video counts) was not re-tested in this round; the rest was.

---

## Windows / cmd Quick Start
Below are two ways to install and run on Windows. **We recommend Python’s built‑in `venv`**. 
Conda works, but is heavier and can be slower to solve environments.

### Option A — Using `venv` (recommended)
1) **Install Python 3.11+** from python.org and check it’s on PATH:
   ```cmd
   python --version
   ```
2) **Create & activate a virtual environment** (in your project folder, e.g. `X:\YTLSBAT`):
   ```cmd
   cd X:\YTLSBAT
   python -m venv .venv
   .venv\Scripts\activate
   ```
3) **Install requirements**:
   ```cmd
   pip install --upgrade pip
   pip install -r requirements.txt
   ```
4) **Run the CLI** (example with your command):
   ```cmd
   python "X:\YTLSBAT\YTLSBAT.py" --url "https://www.youtube.com/watch?v=K8t_F7nAiLo" --out out --api-key YOUR_API_KEY_HERE --batch-size 50 --max-units 9900
   ```
   *(If you don’t need author enrichment, omit `--api-key`.)*

5) **Run the GUI**:
   ```cmd
   streamlit run ytlsbat_gui.py
   ```
   Upload `out\chat.csv` (and optionally `out\authors.csv`).

### Option B — Using **Conda** (works, but heavier)
1) **Create env** (example name `ytlsbat`):
   ```cmd
   conda create -n ytlsbat python=3.11 -y
   conda activate ytlsbat
   ```
2) **Install requirements**:
   ```cmd
   pip install --upgrade pip
   pip install -r requirements.txt
   ```
3) **Run the CLI** (your example):
   ```cmd
   X:\Miniconda3\envs\ytlsbat\python.exe YTLSBAT.py --url "https://www.youtube.com/watch?v=K8t_F7nAiLo" --out out --api-key API_KEY_GOOGLE_HERE --batch-size 50 --max-units 9900
   ```
4) **Run the GUI**:
   ```cmd
   streamlit run ytlsbat_gui.py
   ```

> **Tip:** In Conda, `python` usually points to the env’s interpreter once activated, so you can shorten the CLI command to:
> ```cmd
> python YTLSBAT.py --url "https://www.youtube.com/watch?v=K8t_F7nAiLo" --out out --api-key API_KEY_GOOGLE_HERE --batch-size 50 --max-units 9900
> ```

---
## Notes on API key and “coins” (quota)
- YouTube Data API v3 **free daily quota**: **10,000 units**.
- The enrichment call we use (`channels.list?part=statistics`) costs **1 unit per call**; we batch up to **50 channels** per call → **units ≈ ceil(authors/50)**.
- Example:
  - 120 authors → 3 calls → **3 units**.
  - 9,600 authors → 192 calls → **192 units**.
- Use `--max-units` to set a hard ceiling (defaults to 9900). Use `--dry-run` to preview usage with zero cost.

---
## End‑to‑End on Windows (venv)
```cmd
REM 1) Open cmd and go to your project
cd X:\YTLSBAT

REM 2) Create & activate venv
python -m venv .venv
.venv\Scripts\activate

REM 3) Install deps
pip install --upgrade pip
pip install -r requirements.txt

REM 4) Run CLI (with API enrichment)
python "X:\YTLSBAT\YTLSBAT.py" --url "https://www.youtube.com/watch?v=K8t_F7nAiLo" --out out --api-key YOUR_API_KEY_HERE --batch-size 50 --max-units 9900

REM 5) Or run GUI
streamlit run ytlsbat_gui.py
```

---
## Troubleshooting (Windows)
- **“python” is not recognized** → Add Python to PATH or run via full path: `"C:\\Python311\\python.exe" -m venv .venv` then `.venv\Scripts\activate`.
- **PermissionError writing in `X:\`** → open cmd **as Administrator** or choose a folder you own (e.g., `C:\Users\<you>\YTLSBAT`).
- **Long paths** → Keep the project folder name short; Windows sometimes dislikes very long paths.
- **Streamlit rerun** → Use `st.rerun()` (not `experimental_rerun`).

---
## TL;DR (Quick Start)
1) **Install** Python 3.11+ and run:
   ```bash
   pip install -r requirements.txt
   ```
2) **(Optional but recommended)** Get a **YouTube Data API v3 key** from Google Cloud. Keep daily usage **< 10,000 units** (free tier). See **Quota math** below.
3) **Download a stream’s chat** and (optionally) enrich authors with API data:
   ```bash
   python YTLSBAT.py --url "https://www.youtube.com/watch?v=VIDEOID" --out out --api-key YOUR_KEY
   ```
   This writes `out/chat.csv`, `out/authors.csv`, `out/timeseries.csv`, plus an HTML report.
4) **Open the GUI** to explore visually:
   ```bash
   streamlit run ytlsbat_gui.py
   ```
   Upload `chat.csv` and (optionally) `authors.csv`. Tune filters, export a ZIP report.

---
## Installation & Environment
- **Python**: 3.11 or newer (yt-dlp requires it).
- **Install deps** (from the supplied `requirements.txt`):
  ```bash
  python -m venv .venv && source .venv/bin/activate  # (Windows: .venv\Scripts\activate)
  pip install --upgrade pip
  pip install -r requirements.txt
  ```
- **Key libraries**:
  - `yt-dlp`: grabs video metadata **and the chat replay** (the `live_chat` track) without API usage.
    YouTube changes often; if downloads start failing, first run `pip install -U yt-dlp`.
    yt-dlp also recommends a JavaScript runtime for YouTube (e.g. [Deno](https://deno.com): `winget install DenoLand.Deno`).
  - `requests`: calls YouTube Data API (only if you provide a key).
  - `streamlit`, `plotly`, `wordcloud`: GUI and visuals.

> Tip: If the chat download fails for certain videos, it’s often because the stream has no replay, is still live, or YouTube is throttling. Update yt-dlp, try another stream, or re-run later.

---
## Getting a YouTube Data API Key (Optional)
You only need a key if you want **author enrichment** (subs/video_count). Everything else works **without** a key.

1) Go to **Google Cloud Console** → create a project.
2) Enable **YouTube Data API v3** for that project.
3) Create **API Credentials → API key**. Copy it.
4) Use it in CLI: `--api-key YOUR_KEY`.

### Quota & Cost
- Default daily quota: **10,000 units/day** (free).
- API calls we use: `channels.list?part=statistics` → **1 unit per call**.
- We batch up to **50 channels per call**. So **units ≈ ceil(unique_channels / batch_size)**.

**Examples:**
- 120 unique authors with channel IDs → batch 50 → calls = ceil(120/50)=3 → **3 units**.
- 5,000 authors → batch 50 → 100 calls → **100 units**.
- Your daily free pool is 10,000 units; our defaults cap at **9,900 units** for safety.

> The daily quota resets at **midnight Pacific Time (PT)**, not your local timezone.

---
## CLI: `YTLSBAT.py`
Purpose: fetch metadata + chat replay, compute per‑minute stats, author metrics, optional API enrichment, then save outputs and a quick HTML report.

### Usage
```bash
python YTLSBAT.py \
  --url "https://www.youtube.com/watch?v=VIDEOID" \
  --out out \
  [--api-key YOUR_KEY] [--batch-size 50] [--max-units 9900] [--yes] [--dry-run]
```
**Args:**
- `--url` (required): YouTube URL or ID.
- `--out` (required): output directory (created if missing).
- `--api-key` (optional): enable author enrichment via API.
- `--batch-size` (optional): 1–50 (50 is API limit). Larger → fewer calls.
- `--max-units` (optional): hard ceiling on API usage; default **9900**.
- `--yes` (optional): skip confirmation prompts and proceed.
- `--dry-run` (optional): only estimate API usage (no actual calls).

### What it writes
- `chat.csv` — full chat: timestamp, author, author_channel_id, message, type.
- `authors.csv` — per‑author metrics plus optional API columns (`subs`, `video_count`).
- `timeseries.csv` — per‑minute throughput and diversity.
- `report.html` — small, static summary for quick sharing.

### Author metrics (in plain English)
- **messages** — how many messages that author wrote.
- **avg_gap_s** — the typical time gap (seconds) between their messages.
- **repetition_ratio** — share of their messages that were repeats.
- **avg_len** — average message length (characters).
- **msg_entropy** — vocabulary variety (higher = more varied).
- **bot_score** (derived in report): higher means more bot‑like, influenced by many short repeats, very fast cadence, very short messages.

### Typical workflows
- **No API mode** (zero cost):
  ```bash
  python YTLSBAT.py --url "..." --out out
  ```
  Then open `ytlsbat_gui.py` and upload `out/chat.csv` (and `out/authors.csv` if created).

- **With API enrichment**:
  ```bash
  python YTLSBAT.py --url "..." --out out --api-key $YT_API_KEY --batch-size 50 --max-units 9900 --yes
  ```
  This adds `subs` and `video_count` where available.

---
## GUI: `ytlsbat_gui.py`
Purpose: interactively explore chat, identify likely automation, spot ad/self‑promo spikes, and export a compact report.

### Launch
```bash
streamlit run ytlsbat_gui.py
```
Then in the browser:
- **Upload `chat.csv`** (required).
- **Upload `authors.csv`** (optional, unlocks author analytics). When you upload it, the GUI automatically sets **“Minimum messages per author”** to **2** to filter out one‑off noise (you can change it back).

### Settings (Sidebar)
**Normalize case (a→A)** — treat “Hi” and “hi” as the same.

**Collapse repeated letters** — turns “YOOOO” → “YOO” so stretched spam doesn’t fragment the counts.

**Time interval (seconds)** — how much time each point on the chart summarizes. **Bigger interval = smoother graph.**

**Maximum intervals** — performance cap. If your chosen interval would produce more intervals than this cap, **Auto‑fit** widens the interval so the chart stays fast.

**Auto‑fit intervals for speed** — do the widening automatically when needed.

**Time unit** — Seconds / Minutes / Hours / H:MM. Hovers always show **human time** (e.g., `5:57`).

**Start/End time** — analyze a sub‑range of the stream (`-1` end means “to the end”).

**Top messages to show + All** — cap or show all unique messages in the ranking table.

**Message filters**
- **Include keywords** — keep messages that contain any of these (comma‑separated).
- **Exclude keywords** — drop messages that contain any of these.
- **Advanced patterns (optional)** — power‑user matching syntax; leave empty if unsure.

**Show author details (authors.csv)** — toggles the analytics panel.

**Minimum messages per author** — hide very low‑activity accounts. **When authors.csv is loaded, default jumps to 2.**

**Minimum suspicion score** — `0–10`. **0 = include everyone.** Raise to focus on more bot‑like accounts.

### Main Panels
**KPI strip** — totals and averages across your chosen time range.

**Messages over time (chart)**
- **Blue line:** messages per interval.
- **Orange line:** share of ad/self‑promo in each interval (%). (Keywords like *member, subscribe, join, donate, promo code*.)
- Hovers use **human time** (H:MM or H:MM:SS), so you never see decimals like `5.97h` or `116.67m`.
- X‑axis is clamped to real data (no drifting empty space).

**Top Messages**
- Ranking of most frequent messages.
- **Find in chat** — quick keyword search across the filtered range.
- Click **See who said a message** to break a line down by author.

**Author analytics (from authors.csv)**
- Columns (with plain meanings):
  - **#** — rank (starts at 1).
  - **Author** — display name.
  - **Author channel id** — their channel ID.
  - **Messages** — total messages in this chat.
  - **Typical gap (sec)** — usual gap between their messages.
  - **Avg length (chars)** — typical message length.
  - **Repeat share** — how often they repeat the same message.
  - **Vocab variety** — how diverse their words are.
  - **Suspicion score (0–10)** — higher looks more automated (short/fast/repetitive/low variety).
  - **Subscribers/Video count** — shown only if present; hidden when missing.

- **Overlay chart** — splits activity by:
  - **Most likely organic authors** (blue)
  - **Most likely automated/bot farms** (red)
  Threshold is controlled by your **Minimum suspicion score** filter.

**Insights** — one‑line summary of ad/self‑promo share.

**Word Cloud** — visual of frequent words.
- **Dark background** toggle.
- Scales with the page; PNG download is full‑resolution.

**Save Report** — one‑click ZIP with:
- `summary.html` — compact narrative & key metrics.
- `top_messages.csv` — respects filters.
- `activity.csv` — time, messages per interval, ad/self‑promo share.
- (Optional) `wordcloud.png` — if you saved it separately.

### Reading the Suspicion Score (both tools)
The score increases when an account:
- Posts **many very short** messages,
- Repeats **the same string** a lot,
- Posts with **very small gaps** between messages,
- Shows **low vocabulary variety**.

> It’s a **heuristic**—use it together with the chart, the Top Messages table, and the overlay to spot suspicious surges.

---
## Quota Math Cheat‑Sheet (the “coins”)
**Goal:** enrich authors (subs/video_count) without blowing through your free quota.

- **Units used** ≈ **ceil(Unique channel IDs / Batch size)**
- **Batch size** defaults to **50** (the API maximum). Keep it at 50 for efficiency.
- **Daily free pool**: 10,000 units.

**Worked examples**
- 740 unique authors → `ceil(740/50)=15` calls → **15 units** (way under free 10k).
- 9,600 unique authors → `ceil(9600/50)=192` calls → **192 units**.
- **Cap** with `--max-units`: set it to **200** to guarantee you won’t exceed 200 units, even if more authors exist (the script will enrich a subset and continue safely).

**Safety switches**
- `--dry-run` prints the plan without calling the API.
- `--max-units` (defaults to 9,900) hard‑stops before you hit the 10k daily cap.
- `--yes` suppresses interactive confirmation.

---
## Typical End‑to‑End Workflow
1) Run the **CLI** (`YTLSBAT.py`) on a livestream replay to pull chat + authors. Add `--api-key` if you want subs/video counts.
2) Open the **GUI** and upload the produced `chat.csv` and `authors.csv`.
3) Set **Time interval** to get a smooth but responsive chart; keep **Auto‑fit** on.
4) Use **Include/Exclude keywords** to focus on the parts you care about.
5) Raise **Minimum suspicion score** to isolate likely automation; watch the **overlay** to see when it spikes.
6) Check **Top Messages** and drill into **who said it**.
7) Export a **Save Report** ZIP.

---
## Troubleshooting & Gotchas
**“No chat replay” or empty chat**
- Not all streams keep a replay. If `chat.csv` is empty, try another video or verify the URL.

**`yt-dlp` missing or outdated**
- Install requirements again: `pip install -r requirements.txt`.

**Streamlit says `experimental_rerun` doesn’t exist**
- New Streamlit uses `st.rerun()`.

**Warning: “The widget with key X was created with a default value but also had its value set via Session State”**
- Don’t set `st.session_state["that_key"]` in the same run **after** creating the input. In our GUI we now switch defaults based on `authors_loaded` and let the input own the value.

**“arange: cannot compute length”**
- Usually caused by empty data ranges. The GUI now guards against it by skipping overlays when inputs are empty and clamping time ranges.

**Minutes/Hours show decimals (e.g., 5.97)**
- Fixed: hovers now show **H:MM** or **H:MM:SS**. Use **H:MM** unit to force human labels on the x‑axis.

**Slow charts**
- Lower **Maximum intervals** or increase **Time interval (seconds)**. Keep **Auto‑fit** on.

**Word Cloud too large/heavy**
- The GUI auto‑scales the on‑screen view. PNG download remains full‑res.

---
## Data Dictionary (files)
**`chat.csv`**
- `timestamp` — seconds since the stream started (pre-stream waiting-room chat is negative).
- `time_text` — what YouTube showed (string, optional).
- `author` — display name.
- `author_channel_id` — channel ID (may be empty for some messages).
- `message` — the chat text.
- `type` — YouTube’s message type (chat, superchat, etc.).

**`authors.csv`** (fields may vary—these are typical)
- `author`, `author_channel_id` — identity.
- `messages` — total messages.
- `avg_gap_s` — typical message gap in seconds.
- `repetition_ratio` — share of repeats.
- `avg_len` — average message length (chars).
- `msg_entropy` — vocabulary variety (entropy).
- `subs`, `video_count` — from API enrichment (may be missing).
- In the GUI these are renamed to friendly labels (see “Author analytics”).

**`timeseries.csv`**
- Per‑minute aggregates the CLI produced (messages, unique authors, duplicates ratio).

---
## Best Practices
- **Pick a sensible interval**: start at 60s and adjust. If the line is too jagged → increase interval; if too smooth → decrease.
- **Use filters** to isolate ad/self‑promo bursts or spam patterns quickly.
- **Turn up the suspicion score** when you want a “hot” view of likely automation.
- **Export ZIP** for stakeholders: compact, readable, no raw data bundles.
- **Stay quota‑safe**: keep batch size at 50, and rely on `--dry-run` + `--max-units` when in doubt.

---
## Privacy & Ethics
- These tools read public YouTube chat data. Respect privacy and platform terms.
- Don’t dox or harass individuals. Use the findings to **improve community health**, not to target people.

---
## Appendix: Command Examples
**Dry‑run, plan API usage only:**
```bash
python YTLSBAT.py --url "https://youtu.be/VIDEOID" --out out --api-key $YT_API_KEY --dry-run
```

**Strict cap at 200 units, non‑interactive:**
```bash
python YTLSBAT.py --url "https://youtu.be/VIDEOID" --out out --api-key $YT_API_KEY --yes --max-units 200
```

**GUI only (if someone else gave you the CSVs):**
```bash
streamlit run ytlsbat_gui.py
# Upload chat.csv (+ authors.csv if you have it)
```

---
### One‑liner you can quote to sponsors
> “About X% of the chat looked like ad/self‑promo, and Y% of messages likely came from automated accounts—based on short, repeated messages posted at very fast cadence with low word variety. We cross‑checked with the activity chart and author analytics.”

## How it was made

Written in Python with pandas, yt-dlp, Streamlit, Plotly and WordCloud. The 2026-11 refresh (yt-dlp chat
download, timestamp and ad-share fixes, this README and its images) was done together with Claude Code.
The images in `media/` are real screenshots of the GUI on an anonymised copy of one replay, framed by the scripts
in [`media/src/`](media/src/): `capture_gui.py` (Playwright screenshots), `build_demo_gif.py` (the GIF) and
`art.html` (banner, numbers and feature cards).
