from pathlib import Path

import pytest

FIX = Path(__file__).parent / 'fixtures'


@pytest.fixture
def replay_file() -> str:
    return str(FIX / 'replay_live_chat.json')


@pytest.fixture
def live_file() -> str:
    return str(FIX / 'live_live_chat.json')


@pytest.fixture
def replay_df(replay_file):
    from ytlsbat.parse import parse_live_chat_json
    return parse_live_chat_json(replay_file)
