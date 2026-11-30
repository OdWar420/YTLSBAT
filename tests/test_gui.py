"""Headless GUI tests (Streamlit AppTest) with fixture data, no network."""
import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip('streamlit')
ROOT = Path(__file__).parents[1]
APP = ROOT / 'ytlsbat' / 'gui' / 'app.py'


def _app_copy(tmp_path, replacements=()):
    src = APP.read_text(encoding='utf-8')
    src = src.replace('os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))', repr(str(ROOT)))
    for a, b in replacements:
        src = src.replace(a, b)
    p = tmp_path / 'app_under_test.py'
    p.write_text(src, encoding='utf-8')
    return str(p)


def test_replay_url_mode(tmp_path, monkeypatch, replay_file):
    from streamlit.testing.v1 import AppTest
    cache = tmp_path / 'cache'
    (cache / 'K8t_F7nAiLo').mkdir(parents=True)
    shutil.copy(replay_file, cache / 'K8t_F7nAiLo' / 'live_chat.json')
    (cache / 'K8t_F7nAiLo' / 'meta.json').write_text(json.dumps({'id': 'K8t_F7nAiLo', 'title': 'Fixture stream'}))
    monkeypatch.setenv('YTLSBAT_CACHE', str(cache))
    at = AppTest.from_file(_app_copy(tmp_path), default_timeout=120)
    at.run()
    at.text_input(key='replay_url').input('https://www.youtube.com/watch?v=K8t_F7nAiLo')
    at.button(key='analyze_replay').click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [m.label for m in at.metric]
    for want in ('Messages', 'Bot-like share', 'Copy bursts', 'Channel staff & bots'):
        assert want in labels, labels
    assert any('Fixture stream' in md.value for md in at.markdown)


def test_csv_upload_mode(tmp_path, replay_file):
    from streamlit.testing.v1 import AppTest
    from ytlsbat.cli import main
    out = tmp_path / 'out'
    assert main(['audit', '--chat-file', replay_file, '--out', str(out), '--no-store']) == 0
    app = _app_copy(tmp_path, [
        ('up_chat = st.file_uploader(', f'up_chat = open(r"{out / "chat.csv"}", "rb"); _u1 = st.file_uploader('),
        ('up_auth = st.file_uploader(', f'up_auth = open(r"{out / "authors.csv"}", "rb"); _u2 = st.file_uploader('),
    ])
    at = AppTest.from_file(app, default_timeout=120)
    at.run()
    at.radio(key='source').set_value('Upload CSV files')
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert 'Messages' in [m.label for m in at.metric]


def test_v1_authors_csv_still_works(tmp_path, replay_file):
    """authors.csv from YTLSBAT v1 (no suspicion/author_class columns) must still load."""
    import pandas as pd
    from streamlit.testing.v1 import AppTest
    from ytlsbat.cli import main
    out = tmp_path / 'out'
    main(['audit', '--chat-file', replay_file, '--out', str(out), '--no-store'])
    a = pd.read_csv(out / 'authors.csv')
    a[['author', 'author_channel_id', 'messages', 'avg_gap_s', 'repetition_ratio', 'msg_entropy', 'avg_len']].to_csv(out / 'v1.csv', index=False)
    app = _app_copy(tmp_path, [
        ('up_chat = st.file_uploader(', f'up_chat = open(r"{out / "chat.csv"}", "rb"); _u1 = st.file_uploader('),
        ('up_auth = st.file_uploader(', f'up_auth = open(r"{out / "v1.csv"}", "rb"); _u2 = st.file_uploader('),
    ])
    at = AppTest.from_file(app, default_timeout=120)
    at.run()
    at.radio(key='source').set_value('Upload CSV files')
    at.run()
    assert not at.exception, [e.value for e in at.exception]
