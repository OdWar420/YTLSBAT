"""Command line interface: ``ytlsbat <command>``."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from . import __version__


def _add_api_args(p: argparse.ArgumentParser) -> None:
    p.add_argument('--api-key', default=os.environ.get('YT_API_KEY', ''), help='YouTube Data API v3 key (optional; or env YT_API_KEY)')
    p.add_argument('--batch-size', type=int, default=50, help='channels.list batch size (1..50)')
    p.add_argument('--max-units', type=int, default=9900, help='hard ceiling on API units (1 unit per call)')
    p.add_argument('--yes', action='store_true', help='do not prompt before API calls')
    p.add_argument('--dry-run', action='store_true', help='estimate API usage, do not call the API')


def cmd_audit(args: argparse.Namespace) -> int:
    from .enrich import enrich_authors_with_api
    from .parse import CHAT_COLUMNS, parse_live_chat_json
    from .report import render_report
    from .signals import authors_stats, minute_bins, top_repeated_phrases

    if not args.url and not args.chat_file:
        print('error: give a URL or --chat-file', file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)

    meta: dict = {}
    if args.chat_file:
        print(f'[1/6] Using local chat file {args.chat_file}')
        df_chat = parse_live_chat_json(args.chat_file)
        print('[2/6] (no download)')
    else:
        from .fetch import fetch_chat_replay, fetch_video_metadata
        print('[1/6] Fetching video metadata...')
        meta = fetch_video_metadata(args.url)
        print('[2/6] Downloading chat replay (cached after the first run)...')
        try:
            df_chat = fetch_chat_replay(args.url, meta, refresh=args.refresh)
        except Exception as e:  # keep going so the user still gets metadata + an empty report
            print(f'[WARN] Chat replay not available or failed: {e}')
            df_chat = pd.DataFrame(columns=CHAT_COLUMNS)
    print(f'       {len(df_chat)} chat messages')

    chat_csv = os.path.join(args.out, 'chat.csv')
    df_chat.to_csv(chat_csv, index=False)

    print('[3/6] Computing aggregates...')
    ts_df = minute_bins(df_chat)
    ts_csv = os.path.join(args.out, 'timeseries.csv')
    ts_df.to_csv(ts_csv, index=False)
    auth_df = authors_stats(df_chat)

    print('[4/6] Optional API enrichment...')
    enriched_df, used_units, planned_calls, used_api = enrich_authors_with_api(
        auth_df, args.api_key or None, args.batch_size, args.max_units, args.yes, args.dry_run)
    from .score import explain_scores
    enriched_df = explain_scores(enriched_df, df_chat) if not enriched_df.empty else enriched_df
    authors_csv = os.path.join(args.out, 'authors.csv')
    enriched_df.to_csv(authors_csv, index=False)

    print('[5/6] Rendering report...')
    report_path = render_report(meta, df_chat, ts_df, enriched_df, top_repeated_phrases(df_chat), args.out)
    if meta.get('id') and not df_chat.empty and not getattr(args, 'no_store', False):
        from .signals import stream_summary
        from .store import save_audit
        save_audit(meta, enriched_df, stream_summary(df_chat, enriched_df))

    if getattr(args, 'pdf', False):
        from .report import html_to_pdf
        pdf = html_to_pdf(report_path)
        if pdf:
            print(f'       PDF: {pdf}')
    print('[6/6] Done.')
    print('Outputs:')
    for p in (report_path, chat_csv, authors_csv, ts_csv):
        print('  ', p)
    if used_api:
        print(f'[API] Calls used: {used_units} (planned: {planned_calls}). Daily reset: midnight PT.')
    else:
        print('[API] No API calls performed (no key, user skipped, or dry-run).')
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    from .live import run_check
    from .report import render_live_report
    from .store import save_live_check

    os.makedirs(args.out, exist_ok=True)
    try:
        check = run_check(args.url, minutes=args.minutes, interval=args.interval, workdir=args.out)
    except RuntimeError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2
    check.samples.to_csv(os.path.join(args.out, 'viewer_samples.csv'), index=False)
    check.minutes.to_csv(os.path.join(args.out, 'live_minutes.csv'), index=False)
    check.chat.to_csv(os.path.join(args.out, 'chat.csv'), index=False)
    if not check.authors.empty:
        from .score import explain_scores
        check.authors = explain_scores(check.authors, check.chat)
        check.authors.to_csv(os.path.join(args.out, 'authors.csv'), index=False)
    from .baseline import bucket, category_of, compare
    check.metrics['category'] = category_of(check.meta)
    check.metrics['bucket'] = bucket(check.metrics.get('avg_viewers'))
    check.verdict = compare(check.metrics, check.metrics['category'])
    report = render_live_report(check, args.out)
    if args.pdf:
        from .report import html_to_pdf
        html_to_pdf(report)
    cid = save_live_check(check) if not args.no_store else None

    m = check.metrics
    print()
    print(f"  Average viewers ........... {m['avg_viewers'] or 0:,}  ({m['min_viewers'] or 0:,}-{m['max_viewers'] or 0:,})")
    print(f"  Viewers who chatted ....... {m['viewer_chatters']:,}")
    print(f"  Chatters per 1,000 viewers  {m['chatters_per_1000_viewers'] if m.get('chat_available', True) else 'n/a (no live chat)'}")
    print(f"  Messages per minute ....... {m['messages_per_min']}")
    print(f"  Bot-like share of chat .... {(m['bot_like_share_of_viewer_msgs'] or 0) * 100:.0f} %")
    print(f"  Viewer jumps chat ignored . {m['unmatched_jumps']}")
    print()
    for line in check.verdict['sentences']:
        print(f'  - {line}')
    print(f"    (baseline: {check.verdict.get('baseline_source')})")
    print()
    print(f'  Report: {report}' + (f'   (saved as check #{cid})' if cid else ''))
    return 0


def cmd_channel(args: argparse.Namespace) -> int:
    from .channel import audit_channel
    from .report import render_channel_report
    os.makedirs(args.out, exist_ok=True)
    trend = audit_channel(args.channel, last=args.last)
    trend.to_csv(os.path.join(args.out, 'channel_trend.csv'), index=False)
    path = render_channel_report(args.channel, trend, args.out)
    if args.pdf:
        from .report import html_to_pdf
        html_to_pdf(path)
    print(f'Report: {path}')
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    from .channel import audit_stream
    rows = [audit_stream(u) for u in args.urls]
    keys = ['date', 'views', 'duration_min', 'messages', 'viewer_chatters', 'chatters_per_1000_views',
            'bot_like_share', 'copy_bursts', 'staff_messages']
    width = max(len(k) for k in keys)
    print(' ' * width + ''.join(f'  {str(r["title"] or r["video_id"])[:22]:>22}' for r in rows))
    for k in keys:
        print(f'{k:<{width}}' + ''.join(f'  {str(r[k]):>22}' for r in rows))
    return 0


def cmd_db(args: argparse.Namespace) -> int:
    from .store import db_path, list_checks, recurring_accounts
    if args.action == 'recurring':
        rows = recurring_accounts(min_streams=args.min_streams, min_channels=args.min_channels)
        if not rows:
            print('No account seen in that many streams/channels yet (audit more streams first).')
            return 0
        print(f"{'account':<28} {'streams':>7} {'channels':>8} {'msgs':>6} {'avg score':>9}")
        for r in rows:
            print(f"{str(r['name'])[:28]:<28} {r['streams']:>7} {r['channels']:>8} {r['messages']:>6} {r['avg_bot_score']:>9}")
        return 0
    rows = list_checks(limit=args.limit)
    if not rows:
        print(f'No checks stored yet ({db_path()}).')
        return 0
    for r in rows:
        m = r['metrics']
        when = time.strftime('%Y-%m-%d %H:%M', time.localtime(r['started'] or 0))
        print(f"#{r['id']:<4} {when}  {r['kind']:<5} {r['video_id']}  viewers {m.get('avg_viewers') or '-':>7}  "
              f"chatters/1k {m.get('chatters_per_1000_viewers') or '-':>6}  {str(r['title'] or '')[:50]}")
    return 0


def cmd_baseline(args: argparse.Namespace) -> int:
    import json as _json
    from .baseline import aggregate, collect, load_baseline, local_baseline_rows
    if args.action == 'collect':
        kw = {'queries': [q.strip() for q in args.queries.split(',') if q.strip()]} if args.queries else {}
        collect(n=args.streams, minutes=args.minutes, parallel=args.parallel,
                workdir=os.path.join(args.out, 'baseline_runs'), **kw)
        print(f'Local baseline now has {len(local_baseline_rows())} checks.')
    elif args.action == 'export':
        agg = aggregate(local_baseline_rows())
        with open(args.file, 'w', encoding='utf-8') as fh:
            _json.dump(agg, fh, indent=1)
        print(f"Wrote {args.file} ({agg['n_checks']} checks, quantiles only, no stream names or IDs)")
    else:  # show
        base = load_baseline()
        print(f"Baseline: {base.get('source')}")
        for key, g in base.get('groups', {}).items():
            q = g['chatters_per_1000_viewers']
            if q.get('n'):
                print(f"  {key:<18} n={q['n']:<4} chatters/1k  p10 {q['q10']:<7} median {q['q50']:<7} p90 {q['q90']}")
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    app = Path(__file__).parent / 'gui' / 'app.py'
    return subprocess.call([sys.executable, '-m', 'streamlit', 'run', str(app), *args.streamlit_args])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog='ytlsbat', description='YouTube Livestream Bot Audit Tool')
    ap.add_argument('--version', action='version', version=f'ytlsbat {__version__}')
    sub = ap.add_subparsers(dest='command')

    a = sub.add_parser('audit', help='audit a finished stream from its chat replay')
    a.add_argument('url', nargs='?', help='YouTube video URL or ID')
    a.add_argument('--chat-file', help='analyse a local yt-dlp live_chat.json instead of downloading')
    a.add_argument('--out', default='out', help='output directory (default: out)')
    a.add_argument('--refresh', action='store_true', help='re-download even if the chat is cached')
    a.add_argument('--no-store', action='store_true', help='do not save the result in the local database')
    a.add_argument('--pdf', action='store_true', help='also write a PDF of the report (needs Playwright)')
    _add_api_args(a)
    a.set_defaults(func=cmd_audit)

    c = sub.add_parser('check', help='check a LIVE stream: viewer count vs chat, side by side')
    c.add_argument('url', help='URL of a stream that is live right now (watch URL or channel /live URL)')
    c.add_argument('--minutes', type=float, default=15, help='length of the check (default 15)')
    c.add_argument('--interval', type=float, default=60, help='seconds between viewer samples (default 60)')
    c.add_argument('--out', default='out', help='output directory (default: out)')
    c.add_argument('--no-store', action='store_true', help='do not save the result in the local database')
    c.add_argument('--pdf', action='store_true', help='also write a PDF of the report (needs Playwright)')
    c.set_defaults(func=cmd_check)

    b = sub.add_parser('baseline', help='collect / show / export the comparison baseline')
    b.add_argument('action', choices=['show', 'collect', 'export'])
    b.add_argument('--streams', type=int, default=20, help='collect: number of live streams (default 20)')
    b.add_argument('--minutes', type=float, default=5, help='collect: minutes per stream (default 5)')
    b.add_argument('--parallel', type=int, default=6, help='collect: checks at the same time (default 6)')
    b.add_argument('--out', default='out', help='collect: working directory')
    b.add_argument('--file', default='baseline.json', help='export: output file')
    b.add_argument('--queries', help='collect: comma-separated YouTube searches used to find live streams')
    b.set_defaults(func=cmd_baseline)

    ch = sub.add_parser('channel', help="audit a channel's recent streams (replays) as a trend")
    ch.add_argument('channel', help='@handle, channel URL or channel ID')
    ch.add_argument('--last', type=int, default=10, help='number of past streams (default 10)')
    ch.add_argument('--out', default='out', help='output directory (default: out)')
    ch.add_argument('--pdf', action='store_true', help='also write a PDF of the report (needs Playwright)')
    ch.set_defaults(func=cmd_channel)

    cp = sub.add_parser('compare', help='compare finished streams side by side')
    cp.add_argument('urls', nargs='+', help='two or more replay URLs')
    cp.set_defaults(func=cmd_compare)

    d = sub.add_parser('db', help='stored checks; `db recurring` lists accounts seen across many streams')
    d.add_argument('action', nargs='?', choices=['list', 'recurring'], default='list')
    d.add_argument('--limit', type=int, default=20)
    d.add_argument('--min-streams', type=int, default=3)
    d.add_argument('--min-channels', type=int, default=2)
    d.set_defaults(func=cmd_db)

    g = sub.add_parser('gui', help='open the Streamlit GUI')
    g.add_argument('streamlit_args', nargs=argparse.REMAINDER, help='extra arguments passed to streamlit run')
    g.set_defaults(func=cmd_gui)
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # Backwards compatible: `YTLSBAT.py --url ... --out ...` == `ytlsbat audit ...`
    if argv and argv[0].startswith('--') and argv[0] not in ('--version', '-h', '--help'):
        if '--url' in argv:
            i = argv.index('--url')
            url = argv[i + 1]
            argv = argv[:i] + argv[i + 2:]
            argv = ['audit', url, *argv]
        else:
            argv = ['audit', *argv]
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 1
    return args.func(args)
