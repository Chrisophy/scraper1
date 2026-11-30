# -*- coding: utf-8 -*-
# Samsung TV Plus
# IT('s) Possible
# 2026.11.30
import gzip
import json as _json
import threading
import time

import xbmcaddon
from resources.lib import multiquest

SITE_ID = 'samsungtvplus'
SITE_NAME = 'Samsung TV Plus'
SITE_DOMAIN = 'i.mjh.nz'
TYPE = 'live'
GLOBAL_SEARCH = True

_API = 'https://i.mjh.nz/SamsungTVPlus/.channels.json.gz'
_PLAY = 'https://jmp2.uk/{slug}'
_TTL = 3600
_GRID_N = 30
_DESC_MAX = 300

_LOCK = threading.Lock()
_CACHE = {'zeit': 0.0, 'region': '', 'slug': '', 'sender': []}


def _region():
    try:
        wert = str(xbmcaddon.all_settings().get('samsungtv_region') or '').strip().lower()
    except Exception:
        wert = ''
    return wert if wert.isalpha() and 2 <= len(wert) <= 3 else 'de'


def _tag(d):
    return 'stv:' + _json.dumps(d or {}, sort_keys=True, ensure_ascii=False)


def _int(v, d):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _sendungen(roh):
    start_liste = []
    for p in roh or []:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        try:
            start = float(p[0])
        except (TypeError, ValueError):
            continue
        ende, titel, text = None, '', ''
        rest = list(p[1:])
        if isinstance(rest[0], (int, float)) and len(rest) > 1:
            ende = float(rest[0])
            rest = rest[1:]
        titel = str(rest[0] or '')
        if len(rest) > 1 and isinstance(rest[1], str):
            text = rest[1]
        start_liste.append([start, ende, titel, text])
    start_liste.sort(key=lambda r: r[0])
    for i, r in enumerate(start_liste):
        if r[1] is None:
            r[1] = start_liste[i + 1][0] if i + 1 < len(start_liste) else r[0] + 1800
    return [tuple(r) for r in start_liste]


def _laden(neu=False):
    with _LOCK:
        region = _region()
        if not neu and _CACHE['sender'] and _CACHE['region'] == region and time.time() - _CACHE['zeit'] < _TTL:
            return _CACHE
        r = multiquest.get(_API, headers={'User-Agent': 'MovieScout'}, timeout=30)
        if r.status_code != 200 or not r.content:
            if _CACHE['sender'] and _CACHE['region'] == region:
                return _CACHE
            raise RuntimeError('Senderliste nicht erreichbar (HTTP %s)' % r.status_code)
        data = _json.loads(gzip.decompress(r.content).decode('utf-8'))
        reg = (data.get('regions') or {}).get(region) or {}
        slug = str(data.get('slug') or 'samsung/{id}.m3u8')
        sender = []
        for cid, ch in (reg.get('channels') or {}).items():
            if not isinstance(ch, dict) or ch.get('license_url'):
                continue
            sender.append({
                'id': str(cid),
                'name': str(ch.get('name') or cid),
                'no': _int(ch.get('chno'), 9999),
                'group': str(ch.get('group') or 'Sonstige'),
                'logo': str(ch.get('logo') or ''),
                'text': str(ch.get('description') or ''),
                'prog': _sendungen(ch.get('programs')),
            })
        sender.sort(key=lambda c: (c['no'], c['name'].lower()))
        _CACHE.update({'zeit': time.time(), 'region': region, 'slug': slug, 'sender': sender})
        return _CACHE


def _jetzt_danach(c):
    jetzt = time.time()
    cur = nxt = None
    for i, (a, b, t, _) in enumerate(c['prog']):
        if a <= jetzt < b:
            cur = (t, b)
            if i + 1 < len(c['prog']):
                nxt = c['prog'][i + 1][2]
            break
        if a > jetzt and cur is None and nxt is None:
            nxt = t
    teile = []
    if cur:
        teile.append('Jetzt: %s (bis %s)' % (cur[0], time.strftime('%H:%M', time.localtime(cur[1]))))
    if nxt:
        teile.append('Danach: %s' % nxt)
    plot = ' · '.join(teile)
    if c['text']:
        plot = (c['text'] + '\n' + plot) if plot else c['text']
    return plot, (cur[0] if cur else '')


def _item(c, slug):
    plot, jetzt = _jetzt_danach(c)
    return {
        'title': c['name'], 'url': _PLAY.format(slug=slug.format(id=c['id'])), 'poster': c['logo'],
        'is_playable': True, 'live': True, 'plot': plot, 'now': jetzt,
        'params': {}, 'next_func': 'get_hosters',
    }


def _gruppen(sender):
    return sorted({c['group'] for c in sender}, key=lambda s: s.lower())


def _auswahl(sender, g):
    return sender if g == '*' else [c for c in sender if c['group'] == g]


def _grid_entry(g, name, title):
    return {'title': title, 'epg_grid': True, 'epg_name': name, 'is_playable': False, 'next_func': 'epg_grid',
            'url': _tag({'lvl': 'grid', 'g': g}), 'params': {'g': g},
            'plot': 'Was jetzt und später läuft - als Zeitleiste wie in einer Fernsehzeitung. '
                    'OK auf eine laufende Sendung startet den Sender, OK auf eine spätere zeigt die Infos.'}


def epg_grid(url='', params=None):
    params = params or {}
    g = params.get('g') or '*'
    off = max(0, _int(params.get('off'), 0))
    n = max(1, min(60, _int(params.get('n'), _GRID_N)))
    d = _laden()
    kanaele = _auswahl(d['sender'], g)
    meta = {'title': 'TV-Programm', 'epg_meta': True, 'total': len(kanaele), 'off': off, 'wait': False, 'msg': '',
            'is_playable': False, 'next_func': 'load', 'url': 'epgmeta'}
    jetzt = time.time()
    out = [meta]
    for k, c in enumerate(kanaele[off:off + n]):
        it = _item(c, d['slug'])
        it['no'] = str(off + k + 1)
        it['epg'] = [[a, b, t, (x or '')[:_DESC_MAX]] for a, b, t, x in c['prog']
                     if b > jetzt - 3 * 3600 and a < jetzt + 30 * 3600]
        out.append(it)
    return out


def load(url='', params=None):
    params = params or {}
    lvl = params.get('lvl') or 'root'
    try:
        d = _laden(neu=(lvl == 'refresh'))
    except Exception as e:
        return [{'title': 'Senderliste nicht erreichbar: %s' % e, 'is_playable': False, 'next_func': 'load'}]
    if lvl == 'refresh':
        lvl = 'root'
    sender = d['sender']
    if lvl == 'root':
        items = [_grid_entry('*', 'Alle Sender', '[B]📺 TV-Programm – alle Sender[/B]'),
                 {'title': 'Alle Sender (%d)' % len(sender), 'is_playable': False, 'next_func': 'load',
                  'url': _tag({'lvl': 'group', 'g': '*'}), 'params': {'lvl': 'group', 'g': '*'}}]
        for g in _gruppen(sender):
            items.append({'title': '%s (%d)' % (g, len(_auswahl(sender, g))), 'is_playable': False, 'next_func': 'load',
                          'url': _tag({'lvl': 'group', 'g': g}), 'params': {'lvl': 'group', 'g': g}})
        items.append({'title': '[B][ Senderliste aktualisieren ][/B]', 'is_playable': False,
                      'url': 'refresh', 'next_func': 'load', 'params': {'lvl': 'refresh'}})
        return items
    if lvl == 'group':
        g = params.get('g') or '*'
        kanaele = _auswahl(sender, g)
        out = [_item(c, d['slug']) for c in kanaele]
        if kanaele:
            out.insert(0, _grid_entry(g, 'Alle Sender' if g == '*' else g, '[B]📺 TV-Programm dieser Gruppe[/B]'))
        return out
    return []


def search(query=''):
    q = (query or '').strip().lower()
    if not q:
        return []
    try:
        d = _laden()
    except Exception:
        return []
    return [_item(c, d['slug']) for c in d['sender'] if q in c['name'].lower()][:200]


def get_hosters(url='', params=None):
    if not url:
        return []
    ziel = url if url.startswith('http') else _PLAY.format(slug=url)
    return [{'name': 'Samsung TV Plus', 'url': ziel, 'direct': True, 'live': True}]
