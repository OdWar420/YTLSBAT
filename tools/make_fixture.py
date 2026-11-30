"""Anonymise a real yt-dlp live_chat.json (for test fixtures and README images).

Usage: python tools/make_fixture.py SRC DST [--every N] [--pseudonyms] [--scrub word1,word2]

Every author becomes @viewer_NNN (or a random word pair with --pseudonyms, which avoids creating an
artificial "handle family"), channel IDs are hashed, avatars/links/tracking data are dropped, mentions of
authors are replaced, and --scrub removes extra words (e.g. the channel's own name) from messages.
--every N keeps every N-th line (paid/membership items are always kept).
"""
import argparse, hashlib, json, re, sys
_ap = argparse.ArgumentParser()
_ap.add_argument('src'); _ap.add_argument('dst')
_ap.add_argument('--every', type=int, default=1)
_ap.add_argument('--pseudonyms', action='store_true')
_ap.add_argument('--scrub', default='')
_args = _ap.parse_args()
src, dst = _args.src, _args.dst
DROP = {'authorPhoto', 'contextMenuEndpoint', 'contextMenuAccessibility', 'clickTrackingParams',
        'trackingParams', 'params', 'customThumbnail', 'thumbnails', 'image', 'searchTerms',
        'authorNameTextColor', 'beforeContentButtons', 'onClickCommand',
        'navigationEndpoint', 'creatorHeartButton', 'sources', 'url', 'heartedHoverText', 'heartedAccessibility'}
names = {}
_extra = [w.strip() for w in _args.scrub.split(',') if w.strip()]
SCRUB = [(r'https?://\S+', '[link]')] + ([(r'(?i)\w*(' + '|'.join(map(re.escape, _extra)) + r')\w*', 'streamer')] if _extra else []) + [
         (r'(?<![@\w])[A-Za-z]+[_.][A-Za-z0-9_.]*\d[A-Za-z0-9_]*', 'viewer'), (r'\b[A-Za-z]{3,}\d{2,}\b', 'viewer')]
KEEP = {'@StreamElements', '@Nightbot'}

import os, random as _r
_ADJ = 'misty quiet amber rapid lunar velvet crimson silent golden frozen lucid humble cosmic rusty swift gentle bright hollow wild sunny dusky noble salty brave tiny proud mellow fuzzy stormy jolly'.split()
_NOUN = 'harbor falcon maple ember otter comet willow pixel badger lantern canyon raven tulip glacier mango beacon sparrow cactus meadow nebula walrus pepper thistle orchid summit koala biscuit marble pebble cedar'.split()
_rng = _r.Random(7)
_used = set()
def _pseudo():
    while True:
        n = '@' + _rng.choice(_ADJ).capitalize() + _rng.choice(_NOUN).capitalize()
        if n not in _used:
            _used.add(n); return n
def alias(n):
    if n in KEEP: return n
    if n not in names: names[n] = _pseudo() if _args.pseudonyms else f'@viewer_{len(names) + 1:03d}'
    return names[n]

def cid(x): return 'UC' + hashlib.sha1(('ytlsbat-fixture' + x).encode()).hexdigest()[:22]

def text(t):
    for real, fake in names.items(): t = t.replace(real, fake)
    for a, b in SCRUB: t = re.sub(a, b, t)
    return re.sub(r'^Thanks for subscribing .+? (\S+)$', r'Thanks for subscribing @viewer \1', t)

def walk(o, key=None):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k in DROP and k not in ('authorPhoto', 'customThumbnail'): continue
            if k == 'authorPhoto' and isinstance(v, dict):
                u = ((v.get('thumbnails') or [{}])[0].get('url') or '')
                out[k] = {'thumbnails': [{'url': 'https://yt4.ggpht.com/ytc/anon' if '/ytc/' in u else 'https://yt4.ggpht.com/anon'}]}
                continue
            if k == 'customThumbnail':
                out[k] = {}
                continue
            if k == 'authorName' and isinstance(v, dict) and 'simpleText' in v:
                out[k] = {'simpleText': alias(v['simpleText'])}
            elif k in ('authorExternalChannelId',) and isinstance(v, str):
                out[k] = cid(v)
            elif k == 'id' and isinstance(v, str) and len(v) > 20:
                out[k] = hashlib.sha1(v.encode()).hexdigest()[:26]
            else:
                out[k] = walk(v, k)
        return out
    if isinstance(o, list): return [walk(x, key) for x in o]
    if isinstance(o, str) and key in ('text', 'simpleText', 'label', 'tooltip'): return text(o)
    return o

lines = [json.loads(l) for l in open(src, encoding='utf-8') if l.strip()]
# pass 1: collect author names in order so mentions can be replaced
for l in lines:
    for m in re.findall(r'"authorName": \{"simpleText": "([^"]+)"', json.dumps(l, ensure_ascii=False)): alias(m)
keep = [l for i, l in enumerate(lines) if i % _args.every == 0 or 'liveChatPaidMessageRenderer' in json.dumps(l) or 'liveChatMembershipItemRenderer' in json.dumps(l)]
with open(dst, 'w', encoding='utf-8') as fh:
    for l in keep: fh.write(json.dumps(walk(l), ensure_ascii=False) + '\n')
print(len(lines), '->', len(keep))
