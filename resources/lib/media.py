"""Stable catalogue identity and route metadata, never a playback URL."""
import re
from urllib.parse import parse_qs, urlsplit
from .bombuj import BombujError, FILMS, SERIES


def validate(action, params):
    if not re.fullmatch('[a-z_]{1,40}', action) or len(params)>20:
        raise ValueError()
    if any(len(v)>8192 or any(ord(c)<32 and c not in '\n\r\t' for c in v) for v in params.values()):
        raise ValueError()
    if 'options' in params or 'auto' in params:
        raise ValueError()
    if params.get('provider') and not re.fullmatch(r'[a-z0-9.-]{1,70}\.[a-z]{2,12}',params['provider']):
        raise ValueError()
    if params.get('audio') not in (None,'cs','sk','en'):
        raise ValueError()
    if params.get('image'):
        image = urlsplit(params['image'])
        if image.scheme not in ('http','https') or not image.hostname or image.username or '|' in params['image']:
            params.pop('image')
    for name in ('url','referer'):
        if not params.get(name):
            continue
        p = urlsplit(params[name])
        if (p.scheme != 'https' or p.netloc not in ('www.bombuj.si','bombuj.si','serialy.bombuj.si')
                or '|' in params[name] or '\\' in p.path or '..' in p.path or '%' in p.path
                or (action != 'account_list' and re.search(r'/login/|/count|/prihlasit|/delete',p.path,re.I))):
            raise ValueError()
        if action in ('sources','auto','seasons','episodes') or name=='referer':
            identify(params[name])
        if action=='listing' and not p.path.startswith(('/zanre/','/zoznam-serialov/')) and p.path not in ('/','/index.php'):
            raise ValueError()


def identify(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc not in ('www.bombuj.si', 'bombuj.si', 'serialy.bombuj.si'):
        raise BombujError('Neplatný původ položky')
    q = parse_qs(p.query)
    if re.fullmatch(r'/epizody/ajax\d*\.php', p.path):
        slug, number = q.get('url', [''])[0], q.get('seria', [''])[0]
        if re.fullmatch(r'[\w-]+', slug) and re.fullmatch('[0-9]{1,4}', number):
            return 'season:{}:{}'.format(slug, int(number)), SERIES + p.path + '?url={}&seria={}'.format(slug, int(number))
    for kind, pattern, base in [('movie', r'/online-film-([\w-]+)', FILMS),
                                ('tvshow', r'/serial-([\w-]+)', SERIES),
                                ('episode', r'/serial/([\w-]+)-([0-9]{1,4})x([0-9]{1,4})', SERIES)]:
        m = re.fullmatch(pattern, p.path)
        if m:
            parts = [kind, m[1]] + [str(int(n)) for n in m.groups()[1:]]
            return ':'.join(parts), base + p.path
    raise BombujError('Neplatná položka katalogu')


def details(url, label, image='', **values):
    entry = dict(title=label, image=image, url=url, kind='movie')
    try:
        key, _ = identify(url)
    except BombujError:
        return entry  # Older direct playback links lack a detail page.
    fields = key.split(':')
    entry['kind'] = fields[0]
    if fields[0] == 'episode':
        entry.update(season=int(fields[2]), episode=int(fields[3]),
                     show=values.get('show') or fields[1].replace('-', ' ').title())
    for name in ('plot', 'year'):
        if values.get(name):
            entry[name] = values[name]
    return entry
