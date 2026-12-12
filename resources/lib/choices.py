import re
import time
from .source_support import player_host
from .bombuj import BombujError, Transient
from .history import number


def host(source):
    name = player_host(source)[0].lower()
    return name if re.fullmatch(r'[a-z0-9.-]{1,70}\.[a-z]{2,12}', name) else ''


def audio(value):
    return {'český dabing':'cs','slovenský dabing':'sk','anglický dabing':'en',
            'čeština':'cs','slovenština':'sk','angličtina':'en','cs':'cs','cz':'cs','sk':'sk','en':'en'}.get(value.lower(),'')


def quality(source):
    m = re.search(r'\b(360|480|576|720|1080|1440|2160)p\b|\b4k\b', source['title'], re.I)
    return int(m[1] or 2160) if m else 0


def rank(sources, prefs, stats):
    limit = number(prefs.get('maximum'),0,0,8640)
    target = number(prefs.get('quality'),0,0,8640)
    langs = [prefs.get('audio1'),prefs.get('audio2')]
    def score(s):
        name, lang, h = host(s), audio(s['language']), quality(s)
        outcome = stats.get(name,{})
        return (langs.index(lang) if lang and lang in langs else 2,
                0 if name and name == prefs.get('provider') else 1,
                abs(target-h) if target and h else 9999 if target else 0,
                outcome.get('fails',0), -outcome.get('success',0) if prefs.get('last_host')=='true' else 0)
    return sorted([s for s in sources if not limit or quality(s)<=limit],key=score)


def record(db, name, success):
    if not name or host({'url':'https://'+name}) != name or not db.ready:
        return
    with db.transaction() as con:
        old = db.get('health',name,{},con)
        db.put('health',name,{'success':time.time() if success else old.get('success',0),
                              'fails':0 if success else min(3,old.get('fails',0)+1)},con)
        con.execute("DELETE FROM records WHERE kind='health' AND id IN "
                    "(SELECT id FROM records WHERE kind='health' ORDER BY updated DESC LIMIT -1 OFFSET 40)")


def attempt(options, resolve, cancel, fallback):
    for i, option in enumerate(options[:3]):
        if cancel():
            return None, option
        try:
            return resolve(option), option
        except Transient:
            if not fallback or i+1 >= min(3,len(options)):
                raise
    raise BombujError('Žádný dostupný přehrávač')
