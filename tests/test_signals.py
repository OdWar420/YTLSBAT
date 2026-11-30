import numpy as np
import pandas as pd

from ytlsbat.score import bot_like_score, bot_scores
from ytlsbat.signals import authors_stats, gini_coefficient, minute_bins, shannon_entropy, top_repeated_phrases


def _toy():
    return pd.DataFrame({
        'timestamp': [0, 10, 20, 30, 65, 70],
        'author': ['bot', 'bot', 'bot', 'bot', 'human', 'human'],
        'author_channel_id': ['UC1', 'UC1', 'UC1', 'UC1', 'UC2', 'UC2'],
        'message': ['w', 'w', 'w', 'w', 'what map is this?', 'nice play'],
    })


def test_minute_bins():
    ts = minute_bins(_toy())
    assert list(ts['minute']) == [0, 1]
    assert list(ts['messages']) == [4, 2]


def test_authors_stats_seconds_not_microseconds():
    a = authors_stats(_toy()).set_index('author')
    assert a.loc['bot', 'messages'] == 4
    assert a.loc['bot', 'avg_gap_s'] == 10.0
    assert a.loc['bot', 'repetition_ratio'] == 0.75
    assert a.loc['human', 'repetition_ratio'] == 0.0


def test_scores_vectorised_matches_rowwise():
    a = authors_stats(_toy())
    vec = bot_scores(a)
    row = a.apply(bot_like_score, axis=1)
    assert np.allclose(vec.values, row.values)
    s = dict(zip(a['author'], vec))
    assert s['bot'] > s['human']


def test_helpers():
    assert gini_coefficient(np.array([])) == 0.0
    assert gini_coefficient(np.array([1, 1, 1])) == 0.0
    assert shannon_entropy([]) == 0.0
    assert shannon_entropy(['a', 'b']) == 1.0
    assert top_repeated_phrases(_toy(), min_len=1).iloc[0]['phrase'] == 'w'


def test_real_fixture(replay_df):
    a = authors_stats(replay_df)
    assert len(a) > 100
    assert (a['messages'] >= 1).all()
