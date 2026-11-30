"""Optional, quota-safe author enrichment via the YouTube Data API v3."""
from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests


API_COLUMNS = ['subs', 'video_count', 'hidden_subs', 'account_created', 'account_age_days']


def _empty_api_cols(df: pd.DataFrame) -> pd.DataFrame:
    for c in API_COLUMNS:
        if c not in df.columns:
            df[c] = np.nan
    return df


def enrich_authors_with_api(auth_df: pd.DataFrame, api_key: str | None,
                             batch_size: int, max_units: int, auto_yes: bool,
                             dry_run: bool) -> tuple[pd.DataFrame, int, int, bool]:
    """Return (auth_df_enriched, used_units, planned_calls, used_api)
    used_api False means we skipped enrichment (no api_key or aborted).
    """
    if auth_df.empty or not api_key:
        auth_df = auth_df.copy()
        auth_df = _empty_api_cols(auth_df)
        return auth_df, 0, 0, False

    # unique channel ids
    ids = [aid for aid in auth_df['author_channel_id'].tolist() if aid]
    ids = list(dict.fromkeys(ids))  # de-duplicate, keep order
    U = len(ids)
    if U == 0:
        auth_df = auth_df.copy()
        auth_df = _empty_api_cols(auth_df)
        return auth_df, 0, 0, False

    # enforce batch-size 1..50 (API limit)
    if batch_size < 1:
        batch_size = 1
    if batch_size > 50:
        batch_size = 50

    planned_calls = math.ceil(U / batch_size)
    planned_units = planned_calls  # 1 unit per channels.list call (snippet+statistics together still cost 1)

    print(f"[API] Unique channels to enrich: {U}")
    print(f"[API] Batch size: {batch_size}")
    print(f"[API] Planned calls: {planned_calls} (units: {planned_units})")
    print(f"[API] Max units allowed this run: {max_units}")
    print("[API] Daily quota resets at midnight Pacific Time (PT).")

    if dry_run:
        print("[API] Dry-run: skipping API calls.")
        auth_df = auth_df.copy()
        auth_df = _empty_api_cols(auth_df)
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
            auth_df = _empty_api_cols(auth_df)
            return auth_df, 0, planned_calls, False

    subs_map = {}
    hidden_map = {}
    created_map = {}
    vids_map = {}
    used_calls = 0

    for i in range(0, min(U, allowed_ids), batch_size):
        if used_calls >= allowed_calls:
            break
        chunk = ids[i:i+batch_size]
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={'part': 'snippet,statistics', 'id': ','.join(chunk), 'key': api_key},
                timeout=20,
            )
            data = r.json()
            if 'error' in data:
                err = data['error']
                reason = ((err.get('errors') or [{}])[0]).get('reason', '')
                print(f"[API] Error {err.get('code')}: {err.get('message')} ({reason})")
                if reason in ('quotaExceeded', 'dailyLimitExceeded', 'keyInvalid', 'forbidden') or err.get('code') in (400, 403):
                    print("[API] Stopping enrichment; continuing without further API data.")
                    used_calls += 1
                    break
            for item in data.get('items', []):
                cid = item['id']
                st = item.get('statistics', {})
                subs_map[cid] = int(st['subscriberCount']) if 'subscriberCount' in st else np.nan
                vids_map[cid] = int(st['videoCount']) if 'videoCount' in st else np.nan
                hidden_map[cid] = bool(st.get('hiddenSubscriberCount', False))
                created_map[cid] = (item.get('snippet') or {}).get('publishedAt')
        except Exception as e:
            print(f"[API] Warning: request failed ({type(e).__name__})")
        used_calls += 1
        # hard stop if we ever exceed max_units (defensive)
        if used_calls >= max_units:
            print("[API] Hard ceiling reached. Stopping API calls and continuing without further enrichment.")
            break

    out = auth_df.copy()
    out['subs'] = out['author_channel_id'].map(subs_map).astype('float')
    out['video_count'] = out['author_channel_id'].map(vids_map).astype('float')
    out['hidden_subs'] = out['author_channel_id'].map(hidden_map)
    created = pd.to_datetime(out['author_channel_id'].map(created_map), utc=True, errors='coerce', format='ISO8601')
    out['account_created'] = created.dt.strftime('%Y-%m-%d')
    out['account_age_days'] = (pd.Timestamp(datetime.now(timezone.utc)) - created).dt.days.astype('float')
    return out, used_calls, planned_calls, True
