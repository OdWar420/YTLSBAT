"""Calibration of YTLSBAT's two detectors. Prints the numbers published in the README.

1. Viewer inflation (live check verdict), leave-one-out on real baseline checks:
   each measured stream is compared with a baseline built from all the OTHER streams, once as
   measured (x1 -> false-positive rate) and once with its viewer count multiplied by k while the
   chat stays the same (what bought viewers look like). Reports how often the verdict says
   "below" / "far below".

2. Chat bots (account score + copy bursts), synthetic injection into a real chat replay:
   N scripted accounts are added (copy-paste promo lines at clockwork intervals, or short "W"-style
   spam). Reports how many the score (>= 50) and the copy-burst detector catch, and how many of the
   real chat's own viewer accounts get flagged.

Usage: python tools/calibrate.py [--chat tests/fixtures/replay_live_chat.json] [--db PATH]
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ytlsbat.baseline import aggregate, bucket, compare, local_baseline_rows  # noqa: E402
from ytlsbat.coord import copy_bursts  # noqa: E402
from ytlsbat.parse import parse_live_chat_json  # noqa: E402
from ytlsbat.score import SCORE_THRESHOLD, explain_scores  # noqa: E402
from ytlsbat.signals import authors_stats  # noqa: E402


def inflate_rows(row: dict, k: float) -> dict:
    r = dict(row)
    v = (r.get('avg_viewers') or 0) * k
    r['avg_viewers'] = v
    r['bucket'] = bucket(v)
    for key in ('chatters_per_1000_viewers', 'messages_per_min_per_1000_viewers'):
        if r.get(key) is not None:
            r[key] = r[key] / k
    return r


def viewer_inflation(rows: list[dict], factors=(1, 2, 3, 5, 10)) -> pd.DataFrame:
    rows = [r for r in rows if r.get('chatters_per_1000_viewers') is not None and r.get('avg_viewers')]
    out = []
    for k in factors:
        levels = []
        for i, r in enumerate(rows):
            base = aggregate(rows[:i] + rows[i + 1:])
            test = inflate_rows(r, k)
            levels.append(compare(test, test.get('category') or 'Other', base)['level'])
        n = len(levels)
        out.append({'viewers_x': k, 'streams': n,
                    'flagged_below_or_far_below': round(sum(l in ('below', 'far_below') for l in levels) / n * 100, 1),
                    'flagged_far_below': round(sum(l == 'far_below' for l in levels) / n * 100, 1)})
    return pd.DataFrame(out)


PROMO = ['check out my channel for free giveaways', 'sub to me i sub back', 'best stream ever go follow',
         'free skins at my channel link in bio', 'who wants free robux check my page']


def inject_bots(chat: pd.DataFrame, n: int, kind: str, seed: int = 1) -> tuple[pd.DataFrame, set]:
    rng = random.Random(seed)
    t0, t1 = float(chat['timestamp'].min()), float(chat['timestamp'].max())
    rows, names = [], set()
    for i in range(n):
        name = f'@bot_{kind}_{i:03d}'
        names.add(name)
        start = rng.uniform(t0, t1 - 900)
        if kind == 'promo':      # copy-paste promo lines, every ~30 s, all bots in one campaign
            msgs = [PROMO[j % len(PROMO)] for j in range(rng.randint(6, 14))]
            step = 30 + rng.uniform(-1, 1)
            start = t0 + 600 + rng.uniform(0, 10)   # campaign starts together
        else:                    # short hype spam ("W", "1"), every ~8 s, at random times
            msgs = [rng.choice(['W', 'w', 'WW', '1']) for _ in range(rng.randint(8, 25))]
            step = 8 + rng.uniform(-0.5, 0.5)
        for j, m in enumerate(msgs):
            rows.append({'timestamp': start + j * step, 'time_text': '', 'author': name,
                         'author_channel_id': f'UCBOT{kind}{i:05d}', 'message': m, 'type': 'text_message'})
    extra = pd.DataFrame(rows)
    return pd.concat([chat, extra], ignore_index=True).sort_values('timestamp').reset_index(drop=True), names


def bot_injection(chat: pd.DataFrame, n: int = 25) -> pd.DataFrame:
    real_auth = explain_scores(authors_stats(chat), chat)
    real_viewers = real_auth[real_auth['author_class'] == 'viewer']
    real_fp = (real_viewers['suspicion'] >= SCORE_THRESHOLD).mean() * 100
    out = []
    for kind in ('promo', 'spam'):
        mixed, bots = inject_bots(chat, n, kind)
        auth = explain_scores(authors_stats(mixed), mixed)
        by = auth.set_index('author')
        caught = sum(by.loc[b, 'suspicion'] >= SCORE_THRESHOLD for b in bots)
        bursts = copy_bursts(mixed, auth)
        in_bursts = set()
        if not bursts.empty:
            for txt in bursts['text']:
                in_bursts |= set(mixed.loc[mixed['message'] == txt, 'author'])
        out.append({'injected': f'{n} {kind} bots',
                    'score_catches_%': round(caught / n * 100, 1),
                    'copy_bursts_catch_%': round(len(in_bursts & bots) / n * 100, 1),
                    'real_viewers_flagged_%': round(real_fp, 1)})
    return pd.DataFrame(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--chat', default=str(Path(__file__).resolve().parents[1] / 'tests/fixtures/replay_live_chat.json'))
    ap.add_argument('--db', default=None)
    args = ap.parse_args()

    rows = local_baseline_rows(args.db)
    print(f'1) Viewer inflation, leave-one-out over {len(rows)} measured live streams')
    if len(rows) >= 10:
        print(viewer_inflation(rows).to_string(index=False))
    else:
        print('   (needs >= 10 baseline checks: ytlsbat baseline collect)')
    print()
    chat = parse_live_chat_json(args.chat)
    print(f'2) Chat-bot injection into a real replay ({len(chat)} messages, {chat["author"].nunique()} accounts)')
    print(bot_injection(chat).to_string(index=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
