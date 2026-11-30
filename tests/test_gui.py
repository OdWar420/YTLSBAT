"""Headless GUI smoke test with the fixture data."""
import os
from pathlib import Path

import pytest

pytest.importorskip('streamlit')


def test_gui_renders_all_panels(tmp_path, replay_file):
    from streamlit.testing.v1 import AppTest
    from ytlsbat.cli import main

    out = tmp_path / 'out'
    assert main(['audit', '--chat-file', replay_file, '--out', str(out)]) == 0
    src = (Path(__file__).parents[1] / 'ytlsbat' / 'gui' / 'app.py').read_text(encoding='utf-8')
    src = src.replace('up_chat = st.file_uploader(', f'up_chat = open(r"{out / "chat.csv"}", "rb"); _u1 = st.file_uploader(')
    src = src.replace('up_auth = st.file_uploader(', f'up_auth = open(r"{out / "authors.csv"}", "rb"); _u2 = st.file_uploader(')
    src = src.replace('os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))',
                      repr(str(Path(__file__).parents[1])))
    app = tmp_path / 'app_under_test.py'
    app.write_text(src, encoding='utf-8')
    at = AppTest.from_file(str(app), default_timeout=120)
    at.run()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [m.label for m in at.metric]
    assert 'Messages' in labels
    subheaders = [s.value for s in at.subheader]
    for want in ('Top Messages', 'Author analytics (from authors.csv)', 'Word Cloud'):
        assert want in subheaders
