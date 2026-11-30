import json

import pandas as pd

from ytlsbat.live import _step_jumps, live_metrics, run_check
from ytlsbat.parse import parse_live_chat_json


def test_live_metrics_on_fixture(live_file):
    chat = parse_live_chat_json(live_file)
    t0, t1 = chat['wall_ts'].min(), chat['wall_ts'].max() + 1
    samples = pd.DataFrame({'wall_ts': [t0, t0 + 60, t0 + 120, t0 + 180], 'viewers': [8000, 8100, 8050, 8000]})
    m, mins = live_metrics(chat, samples, t0, t1)
    assert m['avg_viewers'] == 8038
    assert m['viewer_chatters'] == chat['author'].nunique()
    assert m['window_chatters_per_1000_viewers'] == round(m['viewer_chatters'] / 8037.5 * 1000, 2)
    per_min = (mins['viewer_chatters'] / mins['viewers'] * 1000).mean()
    assert m['chatters_per_1000_viewers'] == round(per_min, 2)
    assert len(mins) >= 4 and mins['messages'].sum() == m['messages']


def test_ratio_does_not_grow_with_check_length():
    # 10 new chatters every minute, 5,000 viewers: per-minute ratio stays 2.0 whether the check is 2 or 10 minutes
    rows = [{'wall_ts': 60 * mm + i, 'author': f'@a{mm}_{i}', 'message': 'hi'} for mm in range(10) for i in range(10)]
    chat = pd.DataFrame(rows)
    samples = pd.DataFrame({'wall_ts': [60 * mm for mm in range(10)], 'viewers': [5000] * 10})
    short, _ = live_metrics(chat, samples, 0, 120)
    long, _ = live_metrics(chat, samples, 0, 600)
    assert short['chatters_per_1000_viewers'] == long['chatters_per_1000_viewers'] == 2.0
    assert long['window_chatters_per_1000_viewers'] > short['window_chatters_per_1000_viewers']


def test_jump_detection():
    mins = pd.DataFrame({'minute': [0, 1, 2, 3], 'viewers': [1000, 4000, 4000, 1000],
                         'messages': [10, 10, 11, 10]})
    jumps = _step_jumps(mins)
    assert len(jumps) == 2 and not any(j['chat_follows'] for j in jumps)
    mins2 = pd.DataFrame({'minute': [0, 1], 'viewers': [1000, 3000], 'messages': [10, 40]})
    assert _step_jumps(mins2)[0]['chat_follows']


class FakeProc:
    def __init__(self):
        self.done = False
    def poll(self):
        return 0 if self.done else None
    def terminate(self):
        self.done = True
    def wait(self, timeout=None):
        return 0


def test_run_check_with_fakes(tmp_path, live_file):
    lines = open(live_file, encoding='utf-8').read()
    chat = parse_live_chat_json(live_file)
    clock_t = [chat['wall_ts'].min() - 1]

    def clock():
        return clock_t[0]

    def sleep(s):
        clock_t[0] += s

    views = iter([5000, 5200, 5100, 5000, 4900, 5000])

    def sampler(url):
        return next(views), {'id': '4t4AQ15yj1M', 'title': 'Test', 'live_status': 'is_live', 'webpage_url': url}

    def recorder(url, d):
        (d / '4t4AQ15yj1M.live_chat.json.part').write_text(lines, encoding='utf-8')
        return FakeProc()

    check = run_check('https://example/live', minutes=5, interval=60, workdir=tmp_path,
                      sampler=sampler, recorder_start=recorder, sleep=sleep, clock=clock, progress=lambda s: None)
    assert check.metrics['samples'] == 5
    assert check.metrics['messages'] > 0
    assert check.metrics['chatters_per_1000_viewers'] > 0

    from ytlsbat.report import render_live_report
    from ytlsbat.store import list_checks, save_live_check
    path = render_live_report(check, str(tmp_path))
    assert 'chatters per 1,000 viewers' in open(path, encoding='utf-8').read()
    db = tmp_path / 't.db'
    cid = save_live_check(check, db)
    rows = list_checks(db)
    assert rows[0]['id'] == cid and rows[0]['metrics']['samples'] == 5


def test_not_live_is_refused(tmp_path):
    import pytest
    with pytest.raises(RuntimeError):
        run_check('u', minutes=1, workdir=tmp_path, sampler=lambda u: (None, {'live_status': 'was_live'}),
                  progress=lambda s: None)


def test_no_live_chat_is_not_zero():
    chat = pd.DataFrame(columns=['wall_ts', 'author', 'message'])
    samples = pd.DataFrame({'wall_ts': [0, 60, 120], 'viewers': [5000, 5000, 5000]})
    m, _ = live_metrics(chat, samples, 0, 180, chat_available=False)
    assert m['chat_available'] is False and m['chatters_per_1000_viewers'] is None
    from ytlsbat.baseline import aggregate, compare
    v = compare(m, 'Other', {'groups': {}})
    assert v['level'] == 'unknown' and 'no live chat' in v['sentences'][0]
    assert aggregate([dict(m, category='Other', avg_viewers=5000)])['n_checks'] == 0
