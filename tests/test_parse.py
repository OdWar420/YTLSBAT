import json

import pandas as pd

from ytlsbat.parse import CHAT_COLUMNS, _runs_to_text, _time_text_to_seconds, parse_live_chat_json


def test_columns_and_size(replay_df):
    assert list(replay_df.columns)[:len(CHAT_COLUMNS)] == CHAT_COLUMNS
    assert len(replay_df) > 800
    assert replay_df['timestamp'].is_monotonic_increasing


def test_message_types(replay_df):
    types = set(replay_df['type'])
    assert 'text_message' in types
    assert 'paid_message' in types
    assert 'membership_item' in types
    paid = replay_df[replay_df['type'] == 'paid_message']['message'].iloc[0]
    assert paid.startswith('[$')


def test_pre_stream_chat_is_negative(replay_df):
    pre = replay_df[replay_df['time_text'].str.startswith('-')]
    assert len(pre) > 0
    assert (pre['timestamp'] < 0).all()


def test_no_placeholder_or_system_rows(replay_df):
    assert (replay_df['author'] != '').all()


def test_time_text():
    assert _time_text_to_seconds('-9:27') == -567.0
    assert _time_text_to_seconds('1:02:03') == 3723.0
    assert _time_text_to_seconds('') is None
    assert _time_text_to_seconds('abc') is None


def test_runs_with_emoji():
    node = {'runs': [{'text': 'hi '}, {'emoji': {'emojiId': '😭'}},
                     {'emoji': {'isCustomEmoji': True, 'shortcuts': [':yt:']}}]}
    assert _runs_to_text(node) == 'hi 😭:yt:'
    assert _runs_to_text({'simpleText': 'x'}) == 'x'
    assert _runs_to_text(None) == ''


def test_garbage_lines_are_skipped(tmp_path, replay_file):
    p = tmp_path / 'chat.json'
    good = open(replay_file, encoding='utf-8').readline()
    p.write_text('not json\n\n"a bare string"\n42\n' + good + '{"other": 1}\n', encoding='utf-8')
    df = parse_live_chat_json(str(p))
    assert isinstance(df, pd.DataFrame)


def test_live_file_parses(live_file):
    df = parse_live_chat_json(live_file)
    assert len(df) > 10
    assert (df['type'] == 'text_message').all()
