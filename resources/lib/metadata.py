"""Read-only, on-demand TMDB metadata. Never used to resolve playback."""
import json
import re
import time
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

from .media import identify

# Require approved logo and full terms review before enabling network calls.
APPROVED = False
NOTICE = 'This product uses the TMDB API but is not endorsed or certified by TMDB.'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(path, params, token):
    if not APPROVED:
        return {}
    req = Request('https://api.themoviedb.org/3/'+path+'?'+urlencode(params))
    req.add_unredirected_header('Authorization', 'Bearer '+token)
    with build_opener(NoRedirect()).open(req, timeout=5) as response:
        body = response.read(1048577)
    if len(body)>1048576:
        return {}
    return json.loads(body.decode())


def match(rows, kind, name, year):
    def norm(text):
        return ' '.join(text.casefold().split())
    if not year or not name:
        return
    field, date = ('title','release_date') if kind=='movie' else ('name','first_air_date')
    ids = {i['id'] for i in rows if i.get('media_type',kind)==kind and i.get('id')
           and norm(i.get(field,''))==norm(name) and str(i.get(date,''))[:4]==str(year)}
    if len(ids)==1:
        return ids.pop()


def extract(data):
    def art(field):
        path = data.get(field) or ''
        return 'https://image.tmdb.org/t/p/w500'+path if re.fullmatch(r'/[\w-]+\.(jpg|png)',path) else ''
    def names(group):
        return [v['name'][:120] for v in group if v.get('name')][:10]
    crew = data.get('credits',{})
    links = ['https://www.youtube.com/watch?v='+v['key'] for v in data.get('videos',{}).get('results',[])
             if v.get('official') and v.get('type')=='Trailer' and v.get('site')=='YouTube'
             and re.fullmatch(r'[\w-]{11}',v.get('key',''))]
    date = data.get('release_date') or data.get('first_air_date') or data.get('air_date') or ''
    return dict(name=data.get('title') or data.get('name'), plot=(data.get('overview') or '')[:4000],
                date=date, year=date[:4], rating=data.get('vote_average'), runtime=data.get('runtime'),
                directors=names([p for p in crew.get('crew',[]) if p.get('job')=='Director']),
                cast=names(crew.get('cast',[])), country=names(data.get('production_countries',[])),
                genres=names(data.get('genres',[])), poster=art('poster_path') or art('still_path'),
                fanart=art('backdrop_path'), trailer=next(iter(links),''),
                similar=[v.get('title') or v.get('name') for v in data.get('similar',{}).get('results',[])[:6]])


def lookup(db, item, token, fetch=request):
    if not token:
        return {}
    try:
        key,_ = identify(item['url'])
        kind = 'movie' if item['kind']=='movie' else 'tv'
        cached = db.get('meta',key,{})
        if cached.get('until',0)>time.time():
            return cached['value']
        external = item.get('tmdb_id')
        if not external:
            name = item.get('show') or item['title']
            year = item.get('show_year') if item['kind']=='episode' else item.get('year')
            if not year:
                return {}
            result = fetch('search/'+kind,dict(query=name,language='cs-CZ',year=year),token)
            if result.get('total_pages',1)>1:
                return {}
            external = match(result.get('results',[]),kind,name,year)
        if not re.fullmatch('[1-9][0-9]{0,9}',str(external)):
            return {}
        path = kind+'/'+str(external)
        episode = item['kind']=='episode'
        if episode:
            path += '/season/{}/episode/{}'.format(int(item['season']),int(item['episode']))
        value = {}
        for lang in ('cs-CZ','en-US'):
            data = fetch(path,dict(language=lang,append_to_response='credits,videos'+('' if episode else ',similar')),token)
            if not data.get('id'):
                return {}
            if episode:
                if (data.get('season_number'),data.get('episode_number')) != (item['season'],item['episode']):
                    return {}
            elif str(data['id'])!=str(external):
                return {}
            fields = extract(data)
            value.update({k:v for k,v in fields.items() if not value.get(k)})
            if value.get('plot'):
                break
        if db.ready:
            with db.transaction() as con:
                db.put('meta',key,dict(until=time.time()+86400,value=value),con)
                con.execute("DELETE FROM records WHERE kind='meta' AND id IN "
                            "(SELECT id FROM records WHERE kind='meta' ORDER BY updated DESC LIMIT -1 OFFSET 100)")
        return value
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,RecursionError):
        return {}


def apply(item, data):
    item.setArt({k:data[k] for k in ('poster','fanart') if data.get(k)})
    try:
        tag = item.getVideoInfoTag()
        for field, method in [('genres','setGenres'),('country','setCountries'),('date','setPremiered'),
                              ('directors','setDirectors'),('rating','setRating')]:
            if data.get(field):
                getattr(tag,method)(data[field])
        if data.get('runtime'):
            tag.setDuration(int(data['runtime'])*60)
    except (AttributeError,TypeError,ValueError):
        item.setInfo('video',{'genre':data.get('genres',[]),'director':data.get('directors',[]),
                              'premiered':data.get('date',''),'rating':data.get('rating') or 0})
