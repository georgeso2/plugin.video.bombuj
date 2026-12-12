"""Bounded local refinements, never a global catalogue claim."""
import hashlib
from .bombuj import BombujError


def remember(db, query, scope):
    from .library import clean
    query = clean(query,200)
    key = hashlib.sha256((scope+'|'+query.strip().casefold()).encode()).hexdigest()
    with db.transaction() as con:
        db.put('search',key,dict(query=query.strip(),scope=scope),con)
        con.execute("DELETE FROM records WHERE kind='search' AND id IN "
                    "(SELECT id FROM records WHERE kind='search' ORDER BY updated DESC LIMIT -1 OFFSET 30)")


def refine(rows, year='', minimum=0, language='', order=''):
    result = {}
    for item in rows:
        label = item.get('language','').casefold()
        if year and str(item.get('year','')) != year:
            continue
        if minimum and item.get('rating',-1) < minimum:
            continue
        if language == 'Dabing' and 'dabing' not in label:
            continue
        if language == 'Titulky' and 'titul' not in label:
            continue
        result[item['url']] = item
    items = list(result.values())
    if order in ('rating','year'):
        items.sort(key=lambda i:int(i.get(order,-1)),reverse=True)
    if order == 'title':
        items.sort(key=lambda i:i['title'].casefold())
    return items


def pick(dialog, name, labels):
    idx = dialog.select(name, labels)
    if idx < 0:
        raise Cancel()
    return idx


class Cancel(BombujError):
    pass
