"""Local lists and portable, allowlisted personal records."""
import hashlib
import json
import os
import re
import tempfile
import uuid
from .database import title
from .bombuj import BombujError

GROUPS = ('favourite','later','list','member','progress','search')
LIMIT = 4*1024*1024


def clean(text, maximum=300):
    if (not isinstance(text,str) or not text.strip() or len(text)>maximum or
            re.search(r'://|[\x00-\x1f]|(?:bearer |cookie:|token=|password=)',text,re.I)):
        raise ValueError()
    return text.strip()


def name_list(db, name, key=''):
    name = clean(name,60)
    if key and not db.get('list',key):
        raise ValueError()
    key = key or uuid.uuid4().hex
    db.put('list',key,dict(name=name))
    return key


def delete_list(db,key):
    with db.transaction() as con:
        db.remove('list',key,con)
        con.execute("DELETE FROM records WHERE kind='member' AND substr(id,1,32)=?",(key,))


def toggle(db, group, item):
    key, data = title(item)
    with db.transaction() as con:
        if group not in ('favourite','later'):
            if not db.get('list',group,con=con):
                raise ValueError()
            key, group = group+'/'+key,'member'
        if db.get(group,key,con=con):
            db.remove(group,key,con)
        else:
            db.put(group,key,data,con)


def record(group,key,v):
    if group == 'search':
        q,scope = clean(v['query'],200),v['scope']
        if scope not in ('movie','tvshow','all'):
            raise ValueError()
        return hashlib.sha256((scope+'|'+q.casefold()).encode()).hexdigest(),dict(query=q,scope=scope)
    if group == 'list':
        if not re.fullmatch('[a-f0-9]{32}',key):
            raise ValueError()
        return key,dict(name=clean(v['name'],60))
    item = v['item'] if group=='progress' else v
    canonical,data = title(item)
    data['image']=''
    data['title']=clean(item['title'])
    if data.get('show'):
        clean(data['show'])
    if data.get('year') and not re.fullmatch('[0-9]{4}',data['year']):
        raise ValueError()
    if group=='progress':
        pos,total = v['position'],v['duration']
        if (type(v['done']) is not bool or not 0<=pos<=total<=604800 or
                data['kind'] not in ('movie','episode') or (not total and not v['done'])):
            raise ValueError()
        data=dict(item=data,position=pos,duration=total,done=v['done'])
    if item['url'] != data['url']:
        raise ValueError()
    if group=='member':
        canonical=key.split('/')[0]+'/'+canonical
    return canonical,data


def snapshot(db, groups):
    rows=[]
    with db.transaction(False) as con:
        con.execute('BEGIN')
        for group in groups:
            if group not in GROUPS:
                raise ValueError()
            items=db.rows(group,5001,con)
            if len(items)>5000:
                raise ValueError()
            for key, value in reversed(items):
                rows.append([group,*record(group,key,value)])
    return dict(version=1,records=rows)


def decode(raw, groups):
    if len(raw)>LIMIT:
        raise ValueError()
    data=json.loads(raw.decode('utf-8-sig'))
    if data['version']!=1 or not isinstance(data['records'],list) or len(data['records'])>10000:
        raise ValueError()
    result={}
    for group,key,value in data['records']:
        if group not in GROUPS or not isinstance(value,dict) or not isinstance(key,str):
            raise ValueError()
        if group not in groups:
            continue
        canonical, safe = record(group,key,value)
        if canonical!=key:
            raise ValueError()
        result[group,key]=safe
    for group,key in result:
        if group=='member' and ('list',key.split('/')[0]) not in result:
            raise ValueError()
    return result


def merge(db, records):
    with db.transaction() as con:
        for (group,key),value in records.items():
            if db.get(group,key,con=con) is None:
                db.put(group,key,value,con)
        con.execute("DELETE FROM records WHERE kind='search' AND id IN "
                    "(SELECT id FROM records WHERE kind='search' ORDER BY updated DESC LIMIT -1 OFFSET 30)")


def local(path):
    if '..' in path.replace(chr(92),'/').split('/') or not os.path.isabs(path) or path.startswith(('//','\\')) or '://' in path or os.path.islink(path):
        raise BombujError('Vyberte místní soubor nebo složku')
    return path


def export(directory,data,prefix='bombuj'):
    raw=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
    if len(raw)>LIMIT:
        raise ValueError()
    if prefix != 'diagnostika':
        decode(raw,GROUPS)
    path=os.path.join(local(directory),prefix+'-'+uuid.uuid4().hex[:12]+'.json')
    handle,tmp=tempfile.mkstemp(dir=directory)
    try:
        with os.fdopen(handle,'wb') as f:
            f.write(raw)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return os.path.basename(path)


def transfer(items, verify, write, cancel):
    results=[]
    for item in items:
        if cancel():
            break
        site,group = ('films','favourites') if item['kind']=='movie' else ('series','series_favourites')
        try:
            verify(site=site)
            if cancel():
                break
            message='přidáno' if write(group,item['url']) else 'již uloženo'
        except BombujError:
            message='neověřeno, zkontrolujte web'
        results.append(item['title']+' — '+message)
    return results
