import pandas as pd

from ytlsbat.enrich import API_COLUMNS, enrich_authors_with_api
from ytlsbat.parse import EXTRA_COLUMNS
from ytlsbat.signals import (authors_stats, creation_clusters, is_emoji_only, is_known_chat_bot,
                             normalize_text, stream_summary)


def test_badges_and_avatar_parsed(replay_df):
    for c in EXTRA_COLUMNS:
        assert c in replay_df.columns
    assert replay_df['is_moderator'].sum() > 0
    assert replay_df['is_verified'].sum() > 0
    assert replay_df['is_member'].sum() > 0
    assert replay_df['default_avatar'].sum() > 0
    assert replay_df['wall_ts'].notna().all()


def test_live_uses_wall_clock(live_file):
    from ytlsbat.parse import parse_live_chat_json
    df = parse_live_chat_json(live_file)
    assert df.attrs['live'] is True
    assert df['timestamp'].min() == 0.0
    assert df['timestamp'].max() > 60  # minutes of real time, not video offsets


def test_staff_classes(replay_df):
    a = authors_stats(replay_df)
    cls = dict(zip(a['author'], a['author_class']))
    assert cls['@StreamElements'] == 'known_bot'
    assert (a['author_class'] == 'moderator').sum() >= 1
    s = stream_summary(replay_df, a)
    assert s['staff_messages'] > 0
    assert s['viewer_messages'] + s['staff_messages'] == s['messages']
    assert 0 <= s['bot_like_share_of_viewer_msgs'] < 1


def test_new_author_signals():
    df = pd.DataFrame({
        'timestamp': [0, 10, 20, 30, 0, 3, 50, 51],
        'author': ['clock'] * 4 + ['human'] * 4,
        'author_channel_id': ['UC1'] * 4 + ['UC2'] * 4,
        'message': ['W!', 'w', 'WWWW', 'w w', 'gg', 'what a play', '😂😂', 'nice'],
    })
    a = authors_stats(df).set_index('author')
    assert a.loc['clock', 'gap_cv'] == 0.0          # perfectly regular
    assert a.loc['human', 'gap_cv'] > 1.0           # bursty
    assert a.loc['clock', 'near_dup_ratio'] == 0.75  # all four normalise to 'w'
    assert a.loc['human', 'emoji_only_ratio'] == 0.25
    assert (a['author_class'] == 'viewer').all()


def test_text_helpers():
    assert normalize_text('W!!  WWWW') == 'w' == normalize_text('w w')
    assert normalize_text('Hello, World') == 'heloworld'
    assert is_emoji_only('😂😂 🔥')
    assert is_emoji_only(':yt: :hand-pink-waving:')
    assert not is_emoji_only('gg 😂')
    assert is_known_chat_bot('@StreamElements') and is_known_chat_bot('Nightbot')
    assert not is_known_chat_bot('@viewer_001')


def test_autogen_handle():
    df = pd.DataFrame({'timestamp': [0, 1], 'author': ['@user-qz8rk2mf1x', '@realname'],
                       'author_channel_id': ['a', 'b'], 'message': ['hi', 'hi']})
    a = authors_stats(df).set_index('author')
    assert a.loc['@user-qz8rk2mf1x', 'autogen_handle']
    assert not a.loc['@realname', 'autogen_handle']


def test_creation_clusters():
    auth = pd.DataFrame({
        'author': [f'a{i}' for i in range(8)], 'messages': [3] * 8, 'author_class': ['viewer'] * 8,
        'account_created': ['2026-11-01', '2026-11-02', '2026-11-02', '2026-11-03', '2026-11-05',
                            '2019-03-01', '2021-07-09', '2024-01-01'],
    })
    c = creation_clusters(auth)
    assert len(c) == 1 and c.iloc[0]['accounts'] == 5


def test_enrich_snippet_fields(monkeypatch):
    calls = []

    class Resp:
        def json(self):
            return {'items': [{'id': 'UC1', 'statistics': {'subscriberCount': '5', 'videoCount': '0',
                                                           'hiddenSubscriberCount': False},
                               'snippet': {'publishedAt': '2026-11-20T10:00:00Z'}}]}

    def fake_get(url, params=None, timeout=None):
        calls.append(params)
        return Resp()

    monkeypatch.setattr('ytlsbat.enrich.requests.get', fake_get)
    auth = pd.DataFrame({'author': ['x', 'y'], 'author_channel_id': ['UC1', 'UC2'], 'messages': [1, 1]})
    out, used, planned, used_api = enrich_authors_with_api(auth, 'KEY', 50, 10, True, False)
    assert used == 1 and used_api
    assert calls[0]['part'] == 'snippet,statistics'
    for c in API_COLUMNS:
        assert c in out.columns
    row = out.set_index('author').loc['x']
    assert row['account_created'] == '2026-11-20' and row['subs'] == 5 and row['account_age_days'] >= 0
