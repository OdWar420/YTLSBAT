import pandas as pd

from ytlsbat.coord import _shape, copy_bursts, name_families, synchronized_presence
from ytlsbat.signals import authors_stats


def _chat(rows):
    return pd.DataFrame(rows, columns=['timestamp', 'author', 'author_channel_id', 'message'])


def test_copy_burst_found_and_chants_ignored():
    rows = [(100 + i, f'@farm{i}', f'UC{i}', 'Check out my channel!!') for i in range(6)]
    rows += [(200 + i, f'@fan{i}', f'UF{i}', 'W') for i in range(10)]  # short chant: ignored
    rows += [(300, '@solo', 'US', 'check out my channel')]          # alone, later: not part of the burst
    b = copy_bursts(_chat(rows))
    assert len(b) == 1
    assert b.iloc[0]['accounts'] == 6 and b.iloc[0]['span_s'] == 5


def test_word_order_variants_match():
    rows = [(10, '@a', 'A', 'great stream bro'), (12, '@b', 'B', 'bro great stream'),
            (13, '@c', 'C', 'stream great bro'), (15, '@d', 'D', 'great bro stream')]
    assert copy_bursts(_chat(rows)).iloc[0]['accounts'] == 4


def test_staff_excluded_from_bursts():
    rows = [(10 + i, '@StreamElements', 'SE', 'Join the discord now') for i in range(5)]
    rows += [(10, '@a', 'A', 'Join the discord now'), (11, '@b', 'B', 'Join the discord now')]
    assert copy_bursts(_chat(rows)).empty


def test_synchronized_presence():
    rows = []
    for i in range(6):  # six accounts active minute 10..15, three messages each
        rows += [(600 + i, f'@g{i}', f'G{i}', 'hello'), (700 + i, f'@g{i}', f'G{i}', 'nice'), (930 + i, f'@g{i}', f'G{i}', 'bye')]
    rows += [(0, '@x', 'X', 'a'), (100, '@x', 'X', 'b'), (2000, '@x', 'X', 'c')]
    p = synchronized_presence(_chat(rows))
    assert len(p) == 1 and p.iloc[0]['accounts'] == 6 and (p.iloc[0]['first_minute'], p.iloc[0]['last_minute']) == (10, 15)


def test_name_families():
    assert _shape('@kai-x7k2') == '@kai-<a9a9>'
    assert _shape('@realname') is None
    auth = pd.DataFrame({'author': ['@kai-x7k2', '@kai-p9q4', '@kai-m3n8', '@kai-z1z1', '@bob', '@kai-ab'],
                         'messages': [3, 2, 4, 1, 9, 1], 'author_class': ['viewer'] * 6})
    f = name_families(auth)
    assert len(f) == 1 and f.iloc[0]['accounts'] == 4


def test_real_fixture_runs(replay_df):
    from ytlsbat.coord import coordination_summary
    c = coordination_summary(replay_df, authors_stats(replay_df))
    assert set(c['counts']) == {'copy_bursts', 'accounts_in_copy_bursts', 'presence_groups', 'name_families'}


def test_recurring_accounts(tmp_path):
    from ytlsbat.store import connect, recurring_accounts, save_authors
    db = tmp_path / 'r.db'
    with connect(db) as con:
        for vid, ch in (('v1', 'C1'), ('v2', 'C2'), ('v3', 'C3'), ('v4', 'C1')):
            auth = pd.DataFrame({'author': ['@roamer', f'@local_{vid}'], 'author_channel_id': ['UCR', f'UL{vid}'],
                                 'messages': [5, 2], 'repetition_ratio': [0.8, 0.0], 'avg_len': [3, 20],
                                 'avg_gap_s': [5, 60], 'author_class': ['viewer', 'viewer']})
            save_authors(con, vid, ch, auth)
    rows = recurring_accounts(db, min_streams=3, min_channels=2)
    assert len(rows) == 1 and rows[0]['name'] == '@roamer' and rows[0]['streams'] == 4 and rows[0]['channels'] == 3


def test_channel_url():
    from ytlsbat.channel import channel_streams_url
    assert channel_streams_url('@abc') == 'https://www.youtube.com/@abc/streams'
    assert channel_streams_url('abc') == 'https://www.youtube.com/@abc/streams'
    assert channel_streams_url('https://www.youtube.com/@abc/videos') == 'https://www.youtube.com/@abc/streams'
    assert channel_streams_url('UC' + 'x' * 22) == 'https://www.youtube.com/channel/UC' + 'x' * 22 + '/streams'


def test_audit_stream_offline(monkeypatch, tmp_path, replay_file):
    import ytlsbat.fetch as fetch
    from ytlsbat.channel import audit_stream
    from ytlsbat.parse import parse_live_chat_json
    monkeypatch.setenv('YTLSBAT_CACHE', str(tmp_path))
    monkeypatch.setattr(fetch, 'fetch_video_metadata', lambda u: {'id': 'vidX', 'title': 'T', 'channel_id': 'CH',
                                                                  'view_count': 50000, 'duration': 3600, 'upload_date': '20261130'})
    monkeypatch.setattr(fetch, 'fetch_chat_replay', lambda u, m, refresh=False: parse_live_chat_json(replay_file))
    row = audit_stream('https://youtu.be/vidX')
    assert row['date'] == '2026-11-30' and row['messages'] > 800 and row['chatters_per_1000_views'] > 0
    from ytlsbat.store import list_checks
    assert list_checks(kind='audit')[0]['video_id'] == 'vidX'
