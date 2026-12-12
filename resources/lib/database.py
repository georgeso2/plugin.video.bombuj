"""Profile-local SQLite. Single writer transactions are deliberately short."""
import hashlib
import json
import os
import time
from contextlib import contextmanager
from urllib.parse import urlsplit
try:
    import sqlite3
except ImportError:
    sqlite3 = None

from .bombuj import BombujError
from .media import identify

VERSION = 1
KINDS = {'title', 'progress', 'generation', 'favourite', 'later', 'list', 'member',
         'search', 'health', 'subtitle', 'pending', 'session', 'cache', 'meta', 'state'}


def scope(username):
    return hashlib.sha256(('series/' + username.strip()).encode()).hexdigest() if username.strip() else ''


def title(item):
    key, url = identify(item['url'])
    if any(any(token in str(item.get(f,'')).lower() for token in ('://','token=','cookie:','authorization:','bearer ','password='))
           for f in ('title','show','year')):
        raise ValueError()
    data = {'url': url, 'title': str(item.get('title') or key)[:300], 'kind': key.split(':')[0], 'image': ''}
    if key.startswith('season:'):
        data['season'] = int(key.split(':')[2])
    if key.startswith('episode:'):
        data.update(season=int(key.split(':')[2]), episode=int(key.split(':')[3]))
    for field in ('year', 'show'):
        if item.get(field):
            data[field] = str(item[field])[:200]
    image = urlsplit(item.get('image') or '')
    if image.scheme == 'https' and image.hostname in ('www.bombuj.si', 'serialy.bombuj.si', 'bombuj.si') and '/covers/' in image.path:
        data['image'] = 'https://' + image.hostname + image.path
    return key, data


class Store:
    def __init__(self, profile):
        self.path = os.path.join(profile, 'library.sqlite')
        self.ready = False
        self.warning = ''
        self.legacy = os.path.join(profile, 'favourites.json')
        try:
            if not sqlite3 or not os.path.isabs(profile) or profile.startswith(('//', '\\\\')) or '://' in profile:
                raise OSError()
            os.makedirs(profile, exist_ok=True)
            with self.transaction() as con:
                version = con.execute('PRAGMA user_version').fetchone()[0]
                if version not in (0, VERSION):
                    raise OSError()
                if not version:
                    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                        raise OSError()
                    con.execute('CREATE TABLE records(kind TEXT, id TEXT, body TEXT NOT NULL, updated REAL, expires REAL, PRIMARY KEY(kind,id))')
                    con.execute('CREATE INDEX recent ON records(kind,updated DESC)')
                    con.execute('CREATE INDEX expiry ON records(kind,expires)')
                    con.execute('PRAGMA user_version=1')
                con.execute('SELECT body FROM records LIMIT 1')
                con.execute("DELETE FROM records WHERE kind='session' AND expires<?", (time.time(),))
            self.ready = True
            self.migrate()
        except (BombujError, OSError, ValueError):
            self.warning = 'Databáze není dostupná. Ověřte profil, SQLite a zálohu.'
            self.ready = False

    @contextmanager
    def transaction(self, write=True):
        if not sqlite3:
            raise BombujError('SQLite není k dispozici')
        con = None
        try:
            con = sqlite3.connect(self.path, timeout=2)
            if write:
                con.execute('BEGIN IMMEDIATE')
            yield con
            con.commit()
        except sqlite3.Error as exc:
            raise BombujError('Databáze je nedostupná nebo obsazená. Zkuste to znovu.') from exc
        finally:
            if con:
                con.close()  # Rolls back an interrupted transaction.

    def get(self, kind, key, default=None, con=None):
        if not self.ready:
            return default
        if con is None:
            with self.transaction(False) as db:
                return self.get(kind, key, default, db)
        row = con.execute('SELECT body FROM records WHERE kind=? AND id=?', (kind, key)).fetchone()
        if not row:
            return default
        try:
            data = json.loads(row[0])
            if not isinstance(data,dict):
                raise ValueError()
            return data
        except ValueError as exc:
            raise BombujError('Nečitelný záznam v databázi, obnovte zálohu') from exc

    def rows(self, kind, limit=5000, con=None):
        if not self.ready:
            return []
        if con is None:
            with self.transaction(False) as db:
                return self.rows(kind, limit, db)
        return [(key, json.loads(body)) for key, body in con.execute(
            'SELECT id,body FROM records WHERE kind=? ORDER BY updated DESC LIMIT ?', (kind, limit))]

    def put(self, kind, key, data, con=None, expires=0):
        if not self.ready or kind not in KINDS or not isinstance(data, dict):
            raise BombujError(self.warning or 'Neplatný typ záznamu')
        if con is None:
            with self.transaction() as db:
                return self.put(kind, key, data, db, expires)
        con.execute('INSERT OR REPLACE INTO records VALUES (?,?,?,?,?)',
                    (kind, key, json.dumps(data, ensure_ascii=False, allow_nan=False), time.time(), expires))

    def remove(self, kind, key=None, con=None):
        if not self.ready:
            raise BombujError(self.warning)
        if con is None:
            with self.transaction() as db:
                return self.remove(kind, key, db)
        con.execute('DELETE FROM records WHERE kind=? AND (? IS NULL OR id=?)', (kind, key, key))

    def migrate(self):
        if self.get('state', 'legacy') or not os.path.isfile(self.legacy):
            return
        try:
            with open(self.legacy, 'rb') as f:
                raw = f.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError()
            items = json.loads(raw.decode('utf-8-sig'))
            if not isinstance(items, list):
                raise ValueError()
            with self.transaction() as con:
                if self.get('state', 'legacy', con=con):
                    return
                backup = self.legacy + '.' + hashlib.sha256(raw).hexdigest()[:16] + '.bak'
                if not os.path.exists(backup):
                    with open(backup, 'xb') as f:
                        f.write(raw)
                with open(backup, 'rb') as f:
                    if f.read(len(raw)+1) != raw:
                        raise ValueError()
                skipped = 0
                for item in items:
                    try:
                        key, data = title(item)
                    except (KeyError, TypeError, AttributeError, ValueError, BombujError):
                        skipped += 1
                        continue
                    self.put('favourite', key, data, con)
                self.put('state', 'legacy', {'skipped': skipped}, con)
                if skipped:
                    self.warning = 'Některé starší oblíbené zůstaly pouze v původním souboru.'
        except (OSError, ValueError, RecursionError):
            self.warning = 'Převod oblíbených selhal. Původní soubor zůstal zachován.'

    def all(self):
        return [v for _, v in self.rows('favourite')]

    def add(self, item):
        self.put('favourite', *title(item))

    def discard(self, url):
        self.remove('favourite', identify(url)[0])
