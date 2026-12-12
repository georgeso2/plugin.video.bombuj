"""Bounded episode discovery and per-account, add-only outbox."""
import time
from .database import scope
from .media import identify
from .bombuj import SERIES, BombujError


def following(client, item, cancel):
    identity = identify(item['url'])[0].split(':')
    if identity[0] != 'episode':
        return
    _, slug, season, episode = identity
    season, episode = int(season), int(episode)
    if not season or not episode or cancel():
        return
    seasons, _ = client.seasons(SERIES+'/serial-'+slug)
    mapped = {s['season']:s['url'] for s in seasons}
    for number in (season, season+1):
        target, found, seen = mapped.get(number), {}, set()
        if not target:
            return
        while target:
            if target in seen or len(seen)>=5 or cancel():
                return
            seen.add(target)
            rows, target = client.listing(target, kind='episode')
            for row in rows:
                key = identify(row['url'])[0]
                if key.startswith('episode:{}:{}:'.format(slug,number)):
                    found[int(key.split(':')[-1])] = row
        if number == season and episode not in found:
            return
        wanted = episode+1 if number==season else 1
        if wanted in found:
            return found[wanted]
        if max(found or [0]) > wanted:
            return  # gap, wait for the missing episode


def consent(db, addon):
    if addon.getSetting('account_enabled') != 'true' or addon.getSetting('history') != 'true':
        return ''
    key = scope(addon.getSetting('username'))
    return key if db.get('state','sync',{}).get('account') == key else ''


def queue(db, rec, account):
    if not account or account != rec.get('account') or not rec['key'].startswith('episode:'):
        return
    key = account + '/' + rec['key']
    with db.transaction() as con:
        if (rec['generation'] == db.get('generation',rec['key'],{},con)
                and not db.get('pending',key,con=con)):
            db.put('pending',key,dict(url=rec['item']['url'],tries=0,due=0),con)


def pending(db, account):
    return [(k,v) for k,v in db.rows('pending') if account and k.startswith(account+'/')]


def drain(db, account, verify, valid, write):
    for key, row in pending(db,account):
        if row['due'] > time.time() or row.get('uncertain') or row['tries'] >= 3:
            continue
        if not valid():
            return
        try:
            verify()
        except BombujError:
            row['tries'] += 1
            row['due'] = time.time() + 60 * 2**row['tries']
            with db.transaction() as con:
                old = db.get('pending',key,{},con)
                if old and not old.get('uncertain'):
                    db.put('pending',key,row,con)
            return
        if not valid():
            return
        with db.transaction() as con:
            if db.get('pending',key,con=con) != row:
                return
            db.put('pending',key,dict(row, uncertain=True),con)
        try:
            if valid():
                write('series_history',row['url'])
                db.remove('pending',key)
        except BombujError:
            pass  # May have committed remotely. Never repeat an ambiguous write.
        return


def countdown(dialog, seconds, title, cancel, wait):
    dialog.create('Další epizoda',title)
    try:
        for i in range(seconds):
            dialog.update(int(100*i/seconds), '{} · spuštění za {} s'.format(title,seconds-i))
            if cancel() or dialog.iscanceled() or wait(1):
                return False
        return not dialog.iscanceled() and not cancel()
    finally:
        dialog.close()
