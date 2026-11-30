import pandas as pd

from ytlsbat.baseline import _percentile, aggregate, bucket, category_of, compare, pick_spread


def _rows():
    rows = []
    for i in range(30):  # Gaming 1k-5k: chatters/1k spread 5..34
        rows.append({'category': 'Gaming', 'avg_viewers': 2000 + i * 50, 'chatters_per_1000_viewers': 5 + i,
                     'messages_per_min_per_1000_viewers': 2 + i / 10, 'bot_like_share_of_viewer_msgs': 0.05 + i / 300})
    for i in range(10):
        rows.append({'category': 'Music', 'avg_viewers': 8000, 'chatters_per_1000_viewers': 1 + i / 10,
                     'messages_per_min_per_1000_viewers': 1, 'bot_like_share_of_viewer_msgs': 0.0})
    return rows


def test_bucket_and_category():
    assert bucket(999) == '<1k' and bucket(1000) == '1k-5k' and bucket(25000) == '20k+'
    assert bucket(None) is None
    assert category_of({'categories': ['Gaming']}) == 'Gaming'
    assert category_of({'categories': ['Music']}) == 'Music'
    assert category_of({}) == 'Other'


def test_aggregate_has_no_ids_and_groups():
    agg = aggregate(_rows())
    assert agg['n_checks'] == 40
    g = agg['groups']['Gaming|1k-5k']['chatters_per_1000_viewers']
    assert g['n'] == 30 and g['q50'] == 19.5
    assert 'Music|5k-20k' in agg['groups'] and '*|*' in agg['groups']
    text = str(agg)
    assert 'title' not in text and 'video_id' not in text


def test_percentile_interpolation():
    q = {'n': 10, 'q05': 1, 'q10': 2, 'q25': 4, 'q50': 10, 'q75': 20, 'q90': 30, 'q95': 40}
    assert _percentile(10, q) == 0.5
    assert _percentile(100, q) == 0.95
    assert 0 < _percentile(0.5, q) < 0.05


def test_compare_levels():
    base = aggregate(_rows())
    low = compare({'avg_viewers': 3000, 'chatters_per_1000_viewers': 3.0, 'bot_like_share_of_viewer_msgs': 0.6,
                   'unmatched_jumps': 2}, 'Gaming', base)
    assert low['level'] == 'far_below'
    assert 'Gaming streams with 1k-5k viewers' in low['sentences'][0]
    assert any('bot-like' in s for s in low['sentences'])
    assert any('jumped 2 time' in s for s in low['sentences'])
    assert 'not proof' in low['sentences'][-1]
    normal = compare({'avg_viewers': 3000, 'chatters_per_1000_viewers': 20}, 'Gaming', base)
    assert normal['level'] == 'normal'
    # Music 5k-20k: quiet is normal there
    music = compare({'avg_viewers': 8000, 'chatters_per_1000_viewers': 1.4}, 'Music', base)
    assert music['level'] == 'normal'


def test_compare_falls_back_and_unknown():
    base = aggregate(_rows())
    fb = compare({'avg_viewers': 50000, 'chatters_per_1000_viewers': 10}, 'Gaming', base)
    assert fb['group'] == 'Gaming streams'
    assert compare({'avg_viewers': 50000, 'chatters_per_1000_viewers': 10}, 'Gaming', {'groups': {}})['level'] == 'unknown'


def test_pick_spread():
    streams = [{'id': str(i), 'viewers': v} for i, v in enumerate([100, 200, 2000, 3000, 9000, 50000, 60000])]
    picked = pick_spread(streams, 4)
    assert {bucket(s['viewers']) for s in picked} == {'<1k', '1k-5k', '5k-20k', '20k+'}


def test_shipped_baseline_loads():
    from ytlsbat.baseline import shipped_baseline
    b = shipped_baseline()
    assert 'groups' in b
