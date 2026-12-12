"""Anonymous catalogue only. Cache keys never contain raw searches."""
import hashlib
import json
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .bombuj import BombujError, SITE_HOSTS

TTL = dict(genres=86400, listing=900, recent=300, detail=86400, seasons=21600, episodes=1800, search=900)
MAX_ROWS = 160


def normalize(value):
    p = urlsplit(value)
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(sorted(parse_qsl(p.query, keep_blank_values=True))), ''))


def public(value):
    if isinstance(value, dict):
        return all(public(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return all(public(v) for v in value)
    if isinstance(value, str) and ('://' in value or '|' in value):
        p = urlsplit(value)
        return (p.scheme == 'https' and p.netloc in SITE_HOSTS and '|' not in value and
                '/login/' not in p.path and not re.search(r'\.(mp4|mpd|m3u8|webm)$', p.path, re.I) and
                all(k in ('page','sort','title','zaner','url','seria','type') for k,v in parse_qsl(p.query)))
    return True


class Catalog:
    def __init__(self, client, db, cancel=lambda: False, clock=time.time):
        self.client, self.db, self.cancel, self.clock = client, db, cancel, clock
        self.metrics = dict(hit=0, miss=0, elapsed_ms=0)
        self.filters = ''

    def check(self):
        if self.cancel():
            raise BombujError('Načítání zrušeno')

    def count(self, hit, requests):
        if not self.db.ready:
            return
        with self.db.transaction() as con:
            values = self.db.get('state','metrics',{},con)
            for name,amount in [('hit',int(hit)),('miss',int(not hit)),('requests',requests)]:
                values[name] = values.get(name,0) + amount
            self.db.put('state','metrics',values,con)

    def request(self, op, args, read, refresh=False):
        self.check()
        start = time.monotonic()
        raw = json.dumps([op, args, 'cs', self.filters], sort_keys=True)
        key = hashlib.sha256(raw.encode()).hexdigest()
        record = self.db.get('cache', key)
        if not self.client.cookie_path and not refresh and record and record['until'] > self.clock():
            self.count(True,0)
            self.metrics['hit'] += 1
            return record['value']
        self.metrics['miss'] += 1
        before = self.client.requests
        value = read()
        self.metrics['elapsed_ms'] += int(1000 * (time.monotonic()-start))
        self.check()
        self.count(False,self.client.requests-before)
        if (self.db.ready and value and (value.get('title') if isinstance(value,dict) else value[0]) and not self.client.cookie_path and public(value)
                and not (op == 'search' and self.client.search_errors)
                and len(json.dumps(value)) < 128 * 1024):
            until = self.clock() + TTL[op]
            with self.db.transaction() as con:
                con.execute("DELETE FROM records WHERE kind='cache' AND expires<=?", (self.clock(),))
                self.db.put('cache', key, dict(until=until, value=value), con, until)
                con.execute("DELETE FROM records WHERE kind='cache' AND id IN "
                            "(SELECT id FROM records WHERE kind='cache' ORDER BY updated DESC LIMIT -1 OFFSET ?)", (MAX_ROWS,))
        return value

    def listing(self, url, kind=None, section=None):
        op = 'recent' if section == 'nove' else 'episodes' if kind == 'episode' else 'listing'
        return self.request(op, [normalize(url), kind, section], lambda: self.client.listing(url, kind=kind, section=section))

    def seasons(self, url):
        return self.request('seasons', normalize(url), lambda: self.client.seasons(url))

    def genres(self):
        return self.request('genres', [], self.client.genres)

    def search(self, query, scope):
        self.client.search_errors = []
        return self.request('search', [query.strip(), scope], lambda: self.client.search(query, scope))

    def stats(self):
        if not self.db.ready:
            return 0, 0
        with self.db.transaction(False) as con:
            return con.execute("SELECT COUNT(*),coalesce(sum(length(cast(body as blob))),0) FROM records WHERE kind='cache'").fetchone()
