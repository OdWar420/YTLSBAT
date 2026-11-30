import pandas as pd

from ytlsbat.baseline import _percentile, aggregate, bucket, category_of, compare, pick_spread


def _rows():
    rows = []
    for i in range(30):  # Gaming 1k-5k: chatters/1k spread 5..34, not tied to the viewer count
        rows.append({'category': 'Gaming', 'avg_viewers': 2000 + i * 50, 'chatters_per_1000_viewers': 5 + (i * 7) % 30,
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
    assert g['n'] == 30 and g['q50'] == 19.5 and 'q00' in g and 'q100' in g
    assert 'Gaming' in agg['models'] and agg['models']['Gaming']['residuals']['n'] == 30
    assert 'Music|5k-20k' in agg['groups'] and '*|*' in agg['groups']
    text = str(agg)
    assert 'title' not in text and 'video_id' not in text


def test_percentile_interpolation_and_ties():
    import numpy as np
    from ytlsbat.baseline import _summarise
    q = _summarise(list(range(1, 101)))           # 1..100
    assert abs(_percentile(50.5, q) - 0.5) < 0.01
    assert _percentile(1000, q) == 1.0 and _percentile(-1, q) == 0.0
    zeros = _summarise([0] * 20 + list(range(1, 81)))   # 20 % of streams have 0
    p0 = _percentile(0, zeros)
    assert 0.05 <= p0 <= 0.12                        # mid-rank of the tie block, not 0


def test_compare_levels():
    base = aggregate(_rows())
    low = compare({'avg_viewers': 3000, 'chatters_per_1000_viewers': 3.0, 'bot_like_share_of_viewer_msgs': 0.6,
                   'unmatched_jumps': 2}, 'Gaming', base)
    assert low['level'] == 'far_below'
    assert 'Gaming streams with about 3,000 viewers typically have' in low['sentences'][0]
    assert 'far below what is typical' in low['sentences'][0]
    assert any('bot-like' in s for s in low['sentences'])
    assert any('jumped 2 time' in s for s in low['sentences'])
    assert 'not proof' in low['sentences'][-1]
    normal = compare({'avg_viewers': 3000, 'chatters_per_1000_viewers': 30}, 'Gaming', base)
    assert normal['level'] == 'normal' and 'at or above what is typical' in normal['sentences'][0]
    # Music 5k-20k: quiet is normal there
    music = compare({'avg_viewers': 8000, 'chatters_per_1000_viewers': 1.4}, 'Music', base)
    assert music['level'] == 'normal'


def test_compare_falls_back_and_unknown():
    base = aggregate(_rows())
    no_models = dict(base, models={})
    fb = compare({'avg_viewers': 50000, 'chatters_per_1000_viewers': 10}, 'Gaming', no_models)
    assert fb['group'] == 'Gaming streams of all sizes'
    curve = compare({'avg_viewers': 50000, 'chatters_per_1000_viewers': 10}, 'Gaming', base)
    assert curve['group'].endswith('(curve)')
    assert compare({'avg_viewers': 50000, 'chatters_per_1000_viewers': 10}, 'Gaming', {'groups': {}})['level'] == 'unknown'


def test_pick_spread():
    streams = [{'id': str(i), 'viewers': v} for i, v in enumerate([100, 200, 2000, 3000, 9000, 50000, 60000])]
    picked = pick_spread(streams, 4)
    assert {bucket(s['viewers']) for s in picked} == {'<1k', '1k-5k', '5k-20k', '20k+'}


def test_shipped_baseline_loads():
    from ytlsbat.baseline import shipped_baseline
    b = shipped_baseline()
    assert 'groups' in b


def test_models_fit_and_inflation_moves_below_curve():
    from ytlsbat.baseline import expected_ratio, fit_models
    rows = [{'category': 'Gaming', 'avg_viewers': v, 'chatters_per_1000_viewers': 3.0 + (i % 5) * 0.4}
            for i, v in enumerate([500, 800, 1200, 2000, 3500, 5000, 8000, 12000, 20000, 40000] * 2)]
    m = fit_models(rows)['Gaming']
    assert abs(m['b']) < 0.1 and 2.5 < expected_ratio(m, 5000) < 4.5
    base = aggregate(rows)
    honest = compare({'avg_viewers': 5000, 'chatters_per_1000_viewers': 3.8}, 'Gaming', base)
    inflated = compare({'avg_viewers': 50000, 'chatters_per_1000_viewers': 0.38}, 'Gaming', base)  # same chat, x10 viewers
    assert honest['level'] == 'normal' and inflated['level'] == 'far_below'
