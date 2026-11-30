import os

from ytlsbat.cli import main


def test_audit_from_chat_file(tmp_path, replay_file):
    out = tmp_path / 'out'
    rc = main(['audit', '--chat-file', replay_file, '--out', str(out)])
    assert rc == 0
    for f in ('chat.csv', 'authors.csv', 'timeseries.csv', 'report.html'):
        assert (out / f).exists(), f
    html = (out / 'report.html').read_text(encoding='utf-8')
    assert 'Likely bot accounts' in html


def test_legacy_flags_are_translated(tmp_path, replay_file):
    out = tmp_path / 'legacy'
    rc = main(['--chat-file', replay_file, '--out', str(out)])
    assert rc == 0 and (out / 'chat.csv').exists()


def test_no_input_is_an_error(tmp_path):
    assert main(['audit', '--out', str(tmp_path)]) == 2


def test_video_id_from_url():
    from ytlsbat.fetch import video_id_from_url
    assert video_id_from_url('https://www.youtube.com/watch?v=K8t_F7nAiLo') == 'K8t_F7nAiLo'
    assert video_id_from_url('https://youtu.be/K8t_F7nAiLo?t=3') == 'K8t_F7nAiLo'
    assert video_id_from_url('https://www.youtube.com/live/K8t_F7nAiLo') == 'K8t_F7nAiLo'
    assert video_id_from_url('K8t_F7nAiLo') == 'K8t_F7nAiLo'
    assert video_id_from_url('https://www.youtube.com/@somechannel/live') is None


def test_cache_dir_env(tmp_path, monkeypatch):
    from ytlsbat.fetch import cache_dir, cached_chat_path
    monkeypatch.setenv('YTLSBAT_CACHE', str(tmp_path / 'c'))
    assert cache_dir() == tmp_path / 'c'
    assert cached_chat_path('abc').parent.name == 'abc'


def test_version_matches_pyproject():
    # Kept static in pyproject: on Windows (case-insensitive) setuptools' attr lookup
    # would find the YTLSBAT.py shim instead of the ytlsbat package.
    import re
    from pathlib import Path

    import ytlsbat
    text = (Path(__file__).parents[1] / 'pyproject.toml').read_text(encoding='utf-8')
    assert re.search(r'^version = "([^"]+)"', text, re.M).group(1) == ytlsbat.__version__
