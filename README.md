<p align="center">
  <img src="media/ytlsbat-banner-v2.png" alt="YTLSBAT, YouTube Livestream Bot Audit: was that livestream chat people, or scripts? Read the replay and find out." width="100%">
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="yt-dlp" src="https://img.shields.io/badge/data%20via-yt--dlp-d9aa55?style=for-the-badge&logo=youtube&logoColor=white">
  <img alt="Streamlit GUI" src="https://img.shields.io/badge/GUI-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white">
  <img alt="Windows, Linux, macOS" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux%20%7C%20macOS-17130d?style=for-the-badge">
  <img alt="No API key needed" src="https://img.shields.io/badge/API%20key-optional-00d4ff?style=for-the-badge">
  <img alt="Tests" src="https://img.shields.io/badge/tests-53%20passing-12b76a?style=for-the-badge">
</p>

<p align="center">
  <img src="media/demo-v2.gif" alt="The YTLSBAT GUI: verdict compared with other live streams, viewers versus chatters, accounts with the reasons for their score, accounts acting together" width="100%"><br>
  <sub><i>The real GUI: a 5-minute live check of a public stream (not named), and a real 7-hour replay with every name replaced by a pseudonym.</i></sub>
</p>

<p align="center"><b>A viewer counter is easy to inflate.<br>A chat full of real people is not.</b></p>

YTLSBAT answers one question: **does a livestream's viewer count match its chat?** While a stream is live it reads
the viewer count every minute and records the chat at the same time, then tells you how many of those viewers
actually took part, and how that compares with other live streams of the same size and kind. For finished
streams it audits the chat replay: which accounts behave like scripts, which ones act together, and which ones
turn up across many channels. Everything runs on your own PC, needs no login and no API key.

| | |
|---|---|
| 🧭 **Fits your need?** | [Is this for you](#is-this-for-you) |
| ⚡ **Install** | `pip install "ytlsbat[gui] @ git+https://github.com/OdWar420/YTLSBAT"` ([details](#install)) |
| 📡 **Live stream** | `ytlsbat check "<live URL>" --minutes 15` |
| 🔎 **Finished stream** | `ytlsbat audit "<replay URL>"` |
| 🖥️ **GUI** | `ytlsbat gui`, then paste a URL |
| 🧪 **How sure is it?** | [Calibration](#how-sure-is-it) |

> **Not affiliated with YouTube or Google.** YTLSBAT reads public pages and chat the same way your browser does
> (through [yt-dlp](https://github.com/yt-dlp/yt-dlp)). Its findings are evidence to look closer, never proof on
> their own. See [Privacy & Ethics](#privacy--ethics).

<p align="center">
  <img src="media/numbers-v2.png" alt="70 live streams measured for the baseline; 89 percent of 10-times inflated viewer counts flagged, 71 percent at 5 times; 100 percent of 50 scripted accounts caught; 3.6 percent of real viewers flagged; no API key needed" width="100%">
  <br><sub>Measured 2026-11-30 with the code in this repo. How: <a href="#how-sure-is-it">How sure is it?</a></sub>
</p>

## Is this for you?

- [ ] You see a stream with a big viewer number and a quiet chat, and want to know if that is normal.
- [ ] You are a **sponsor, agency or streamer** who wants numbers behind a gut feeling, or a moderator who wants
  to see who floods the chat and when.
- [ ] You can run **Python 3.11+** and a few commands in a terminal (or use the GUI).
- [ ] *(Optional)* a free **YouTube Data API key** if you also want account ages and subscriber counts.

## What it does

<p align="center"><img src="media/built-v2.png" alt="Live check, baseline verdict, explained score, acting together, cross-stream memory, channel trend, replay audit, reports and GUI" width="100%"></p>

| Command | What you get |
|---|---|
| `ytlsbat check <live URL>` | Viewer count every minute + the live chat → **chatters per 1,000 viewers**, messages per minute, bot-like share, viewer jumps the chat ignores, and a verdict against the baseline. |
| `ytlsbat audit <replay URL>` | Full chat replay → per-account suspicion with reasons, accounts acting together, staff separated, HTML report + CSVs. |
| `ytlsbat channel @handle --last 10` | The same audit over a channel's recent streams, as a trend. |
| `ytlsbat compare <url> <url> …` | Finished streams side by side. |
| `ytlsbat db recurring` | Accounts seen chatting in many stored streams across different channels. |
| `ytlsbat baseline show \| collect \| export` | The comparison baseline: see it, grow it with your own measurements, export it. |
| `ytlsbat gui` | Everything above in a browser: paste a URL, read the tabs. |

Add `--pdf` to `check`, `audit` or `channel` for a PDF next to the HTML report.

## Install

**Windows** (cmd or PowerShell; Python 3.11+ from python.org, "Add to PATH" ticked):
```cmd
py -m venv %USERPROFILE%\ytlsbat-env
%USERPROFILE%\ytlsbat-env\Scripts\activate
pip install "ytlsbat[gui] @ git+https://github.com/OdWar420/YTLSBAT"
ytlsbat --version
```

**Linux / macOS:**
```bash
python3 -m venv ~/ytlsbat-env && source ~/ytlsbat-env/bin/activate
pip install "ytlsbat[gui] @ git+https://github.com/OdWar420/YTLSBAT"
```

From a clone: `pip install -e ".[gui]"` (or `pip install -r requirements.txt` and keep using `python YTLSBAT.py` /
`streamlit run ytlsbat_gui.py`, which still work). Optional extras: `[pdf]` for PDF reports
(`playwright install chromium` once). yt-dlp recommends a JavaScript runtime for YouTube, for example
[Deno](https://deno.com) (`winget install DenoLand.Deno`). YouTube changes often: if downloads break,
`pip install -U yt-dlp` first.

## Quick start

```bash
# A stream that is live right now: 15 minutes of viewer samples + chat
ytlsbat check "https://www.youtube.com/watch?v=VIDEOID" --minutes 15

# A finished stream with a chat replay (downloaded once, cached afterwards)
ytlsbat audit "https://www.youtube.com/watch?v=VIDEOID" --out out

# A channel's last 10 streams as a trend
ytlsbat channel @somechannel --last 10

# The GUI
ytlsbat gui
```

A live check prints something like this and writes `out/live_report.html`:

```
  Average viewers ........... 1,846  (1,613-2,022)
  Viewers who chatted ....... 52
  Chatters per 1,000 viewers  9.23
  Messages per minute ....... 28.6
  Bot-like share of chat .... 0 %
  Viewer jumps chat ignored . 0

  - 9.23 chatters per minute per 1,000 viewers. Gaming streams with about 1,846 viewers typically have 2.2,
    so this is at or above what is typical: more chat than about 91 % of measured streams, relative to
    their size (baseline: 45 streams).
  - This is a comparison, not proof: some content (background music, sleeping streams) is naturally quiet.
```

## How it decides

**Chatters per 1,000 viewers** (live check). How many *different* viewers wrote in the chat each minute, divided
by the concurrent viewer count that minute, times 1,000, averaged over the check. Being a per-minute average it does
not grow with the length of the check (5+ minutes recommended). The channel owner, moderators and known chat bots
(StreamElements, Nightbot, Moobot, Fossabot, …) are left out: they are automated or privileged by design. Streams
with chat turned off are reported as "no live chat", never as 0.

**Baseline.** The value only means something next to comparable streams. Within each category (Gaming, Music,
Other) YTLSBAT fits how chat normally scales with the viewer count, and asks how far below that curve this stream
sits compared with the measured streams. A curve instead of size buckets matters: an inflated viewer count would
otherwise just move the stream into a bigger bucket, where chat is naturally thinner. The verdict is *far below*
(further under the curve than 95 % of measured streams), *below* (than 80 %), or *within the normal range*. The shipped baseline is 70 live streams measured on 30 November 2026 (45 Gaming, 10 Music, 15 Other; 8 more had chat disabled and were left out), stored only as quantiles and curve parameters, without stream names or IDs. Collect your own with
`ytlsbat baseline collect`; once you have 20 or more, your own measurements are used.

**Viewer jumps.** A rise or drop of 25 % or more between two minutes that the chat does not follow.

**Suspicion score (0–100) per account**, with the reasons written out:

| Signal | Points |
|---|---|
| Messages that repeat (ignoring case, punctuation and stretched letters) | up to 30 |
| Very short messages (average ≤ 8 characters, ≤ 4 gives more) | 10–15 |
| A message every few seconds (average gap under 12 s) | 10 |
| Clockwork timing (gaps almost identical) | 15 |
| Tiny vocabulary | 10 |
| Many messages | up to 10 |
| Posted the same line as several other accounts within seconds (copy burst) | 25–35 |
| Default avatar / auto-generated name (only on top of other signals) | 5 each |
| Account younger than 30 days (with API key) | 10 |
| Channel member / verified channel / account older than 3 years | −20 / −30 / −10 |

50 or more counts as **bot-like**. Example of the reasons column: *"83 % of messages repeat; messages average
1.0 characters; a message every 0.2 s on average; very regular timing (variation 0.12)"*.

**Acting together.** Copy bursts (the same or reordered line from 4+ accounts within 20 s; short chants like "W"
are ignored), synchronised groups (5+ accounts whose first and last message fall in the same minutes, over 3+
minutes) and handle families (4+ handles built from one template). With an API key also accounts created within
the same week.

## How sure is it?

Measured with [`tools/calibrate.py`](tools/calibrate.py), which anyone can re-run.

**1. Inflated viewer counts.** Every stream in the baseline is compared with a baseline built from all the *other*
streams, first as measured and then with its viewer count multiplied (the chat unchanged, which is what bought
viewers look like):

| Viewer count | Verdict "below" | Verdict "far below" |
|---|---|---|
| as measured (= false alarms) | 22.9 % | 10.0 % |
| × 2 | 40.0 % | 18.6 % |
| × 3 | 58.6 % | 30.0 % |
| × 5 | 71.4 % | 41.4 % |
| × 10 | 88.6 % | 64.3 % |

70 real live streams, leave-one-out. Doubling a count often stays inside normal variation; five- to tenfold
inflation is caught most of the time.

**2. Scripted chat accounts.** 25 scripted accounts are injected into a real 7-hour replay:

| Injected | Caught by the score (≥ 50) | Found as copy bursts |
|---|---|---|
| 25 copy-paste promo accounts (one campaign, a line every ~30 s) | 100 % | 100 % |
| 25 short-spam accounts ("W", "1" every ~8 s) | 100 % | 0 % (short chants are ignored by design) |

On the same replay 3.6 % of the real viewer accounts score 50 or more, mostly people who spam one-letter
messages; the reasons column shows exactly why. Before this test, a copy-paste campaign scored under 50 per
account (each account looks normal alone); joining a copy burst now adds points.

What this does **not** show: there is no public, labelled set of streams known to have bought viewers, so these
numbers measure the detector against simulated inflation and simulated bots, not against confirmed real cases.
Treat a "far below" verdict as a reason to look closer.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="media/gui-v2-live-check.png" alt="Live check tab: verdict box, chatters per 1,000 viewers, viewers versus chatters chart"><br><sub><b>Live check.</b> Verdict against the baseline, viewers (line) vs chatters (bars).</sub></td>
    <td width="50%"><img src="media/gui-v2-accounts.png" alt="Accounts tab: suspicion bars and the reasons per account"><br><sub><b>Accounts.</b> Suspicion 0–100 with the reasons, staff shown by role.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="media/gui-v2-activity.png" alt="Messages over time with ad / self-promo share"><br><sub><b>Overview.</b> Chat volume and ad / self-promo share over a 7-hour replay.</sub></td>
    <td width="50%"><img src="media/gui-v2-organic.png" alt="Organic, bot-like and staff messages over time"><br><sub><b>Organic vs automated.</b> Bot-like accounts in red, staff and chat bots dotted.</sub></td>
  </tr>
</table>

## Output files

| File | Contents |
|---|---|
| `live_report.html` / `report.html` / `channel_report.html` | The readable report (`--pdf` adds a PDF). |
| `viewer_samples.csv`, `live_minutes.csv` | Live check: viewer count per sample; viewers, messages and chatters per minute. |
| `chat.csv` | Every message: `timestamp` (seconds since start), `author`, `author_channel_id`, `message`, `type`, badges. |
| `authors.csv` | Per account: messages, timing, repeats, vocabulary, role, `suspicion`, `reasons`, optional API fields. |
| `timeseries.csv`, `channel_trend.csv` | Per-minute replay stats; per-stream channel trend. |

Raw chat is cached per video and every check is stored in a local SQLite database (`ytlsbat db`), in
`%LOCALAPPDATA%\ytlsbat\cache` on Windows and `~/.cache/ytlsbat` elsewhere (override with `YTLSBAT_CACHE`).

## Optional: YouTube Data API key

Only for account creation dates, subscriber and video counts. Google Cloud Console → new project → enable
**YouTube Data API v3** → Credentials → API key. Then `--api-key YOUR_KEY` (or set `YT_API_KEY`).

- `channels.list` with `snippet,statistics` costs **1 unit per 50 accounts**; the free quota is **10,000 units/day**.
- `--max-units` caps usage (default 9,900), `--dry-run` shows the plan, `--yes` skips the prompt.
- Quota or key errors stop enrichment cleanly. The quota resets at midnight Pacific Time.

## Troubleshooting

- **"stream is not live"** for `check`: use `audit` for finished streams. **"video does not have a chat replay"**:
  the stream had chat disabled or the replay was removed.
- **Downloads fail suddenly**: `pip install -U yt-dlp`; install Deno (see [Install](#install)).
- **`ytlsbat` not found** on Windows: activate the virtual environment, or run `python -m ytlsbat`.
- **Live check shows few viewer samples**: YouTube updates the counter about once a minute; keep checks at 5+ minutes.

## Honest status

- **Verified 2026-11-30**: Linux (Python 3.11, 3.13) and Windows (Python 3.12), 53 automated tests including
  headless GUI tests; real live checks and replay audits against current YouTube with yt-dlp 2026.11.23.
- The baseline is a snapshot of live streams measured on one afternoon; time of day, region and events shift it.
  Grow your own with `ytlsbat baseline collect`.
- Background-music, ambient and "sleeping" streams chat very little by nature; the category split helps but is coarse.
- Heuristics can be gamed and can misfire on enthusiastic fans. Every number in the report shows its reasons.

## Privacy & Ethics

- YTLSBAT reads public YouTube pages and chat. Respect privacy and the platform's terms.
- Don't dox or harass anyone. A low chat ratio or a flagged account is a reason to look closer, not an accusation.
- The images in this README use a real chat with every name replaced; no third-party names or IDs are committed.

## How it was made

Python (yt-dlp, pandas, Streamlit, Plotly, matplotlib). Version 2 (live check, baseline, coordination, explained
score, channel audit, new GUI) was built together with Claude Code. Images in `media/` are real screenshots framed by
the scripts in [`media/src/`](media/src/).
