# -*- coding: utf-8 -*-
"""Kodi entry point for the standalone Bombuj video add-on."""
import os
import json
from datetime import date
import re
import sys
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from resources.lib import bombuj, media, history, choices, episodes, metadata, diagnostics, database, filters
from resources.lib.catalog import Catalog
from resources.lib.library_ui import LibraryUI
from resources.lib.playback import Resolver
from resources.lib.source_support import SourceFilter
from resources.lib.subtitles import SubtitleCache
from resources.lib.storage import Favourites
from resources.lib.database import Store
from resources.lib.auth import COLLECTIONS, COLLECTION_KINDS, LoginError, Session, SessionExpired, collection_site


TITLE = 'Bombuj'


class App(LibraryUI):
    def __init__(self, base_url, handle, addon=None, client=None):
        self.base_url, self.handle = base_url, int(handle)
        self.addon = addon or xbmcaddon.Addon()
        self.profile = xbmcvfs.translatePath(self.addon.getAddonInfo('profile'))
        self.client = client or bombuj.Client(self.profile)
        self._injected = client is not None
        self.db = Store(self.profile)
        self.favourites = self.db if self.db.ready else Favourites(self.profile)
        self.session = Session(self.client, self.profile)
        self._account_checked = {}
        self._authenticated_name = None
        monitor = xbmc.Monitor()
        self.catalog = Catalog(client or bombuj.Client(), self.db, lambda: monitor.abortRequested() is True)
        self.catalog.client.cancel = self.catalog.cancel
        self.client.cancel = lambda: self.catalog.cancel() or self.account_changed()
        self.icon = os.path.join(self.addon.getAddonInfo('path'), 'icon.png')

    def account_changed(self):
        return (self._authenticated_name is not None and
                (self.addon.getSetting('account_enabled') != 'true'
                 or self._authenticated_name != self.addon.getSetting('username')))

    def url(self, action, **params):
        return self.base_url + '?' + urlencode(dict(params, action=action))

    def finish(self, success=True):
        xbmcplugin.endOfDirectory(self.handle, succeeded=success, cacheToDisc=False)

    def notify(self, message, error=False):
        xbmcgui.Dialog().notification(TITLE, message, xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO, 6000)

    def folder(self, title, action, **params):
        item = xbmcgui.ListItem(label=title)
        item.setArt({'icon': self.icon, 'thumb': self.icon})
        xbmcplugin.addDirectoryItem(self.handle, self.url(action, **params), item, True)

    @staticmethod
    def _info(item, entry):
        try:
            tag = item.getVideoInfoTag()
            tag.setTitle(entry['title'])
            tag.setMediaType(entry.get('kind', 'movie'))
            if entry.get('show'):
                tag.setTvShowTitle(entry['show'])
            if entry.get('plot'):
                tag.setPlot(entry['plot'])
            if entry.get('year'):
                tag.setYear(int(entry['year']))
            if entry.get('season'):
                tag.setSeason(int(entry['season']))
            if entry.get('episode'):
                tag.setEpisode(int(entry['episode']))
        except AttributeError:
            info = {'title': entry['title'], 'mediatype': entry.get('kind', 'movie')}
            info.update({key: entry[key] for key in ('plot', 'year', 'season', 'episode') if entry.get(key)})
            if entry.get('show'):
                info['tvshowtitle'] = entry['show']
            item.setInfo('video', info)

    def entry(self, entry, favourite=False):
        label = entry['title']
        progress = {}
        if entry.get('kind') in ('movie','episode') and self.db.ready:
            try:
                progress = self.db.get('progress', media.identify(entry['url'])[0], {})
            except bombuj.BombujError:
                pass
        if progress.get('done'):
            if entry['kind'] == 'episode' and self.addon.getSetting('hide_watched') == 'true' and not entry.get('history'):
                return
            label += ' [zhlédnuto]'
        elif progress.get('duration'):
            label += ' · {:.0%} ({} / {} min)'.format(progress['position']/progress['duration'],
                                                       int(progress['position']/60), int(progress['duration']/60))
        if self.addon.getSetting('show_language') != 'false' and entry.get('language'):
            label += ' [COLOR=gray]({})[/COLOR]'.format(entry['language'])
        if entry.get('prefix'):
            label = entry['prefix'] + ' · ' + label
        item = xbmcgui.ListItem(label=label)
        self._info(item, entry)
        if metadata.APPROVED and self.addon.getSetting('tmdb')=='true' and self.db.ready:
            cached = self.db.get('meta',media.identify(entry['url'])[0],{})
            if cached.get('until',0)>time.time():
                metadata.apply(item,cached['value'])
        item.setArt({'thumb': entry.get('image') or self.icon, 'icon': entry.get('image') or self.icon})
        action = 'seasons' if entry.get('kind') == 'tvshow' else 'sources'
        if entry.get('kind') == 'season':
            action = 'episodes'
        params = {'url': entry['url'], 'label': entry['title'], 'image': entry.get('image', '')}
        if action == 'sources':
            params.update({k: entry[k] for k in ('show', 'year', 'plot') if entry.get(k)})
        elif action == 'episodes':
            params['show'] = entry.get('show', '')
        contexts = []
        if self.addon.getSetting('account_enabled') == 'true':
            actions = {
                'movie': [('Přidat do oblíbených', 'Odebrat z oblíbených', 'favourites'),
                          ('Zhlédnout později', 'Odebrat ze seznamu', 'watchlater')],
                'tvshow': [('Přidat do oblíbených', 'Odebrat z oblíbených', 'series_favourites')],
                'episode': [('Označit jako zhlédnuté', 'Odebrat z historie', 'series_history')],
            }
            for title, remove_title, collection in actions.get(entry.get('kind'), []):
                remove = entry.get('account_collection') == collection and entry.get('_delete_url')
                contexts.append((remove_title if remove else title, 'RunPlugin({})'.format(self.url(
                    'account_remove' if remove else 'account_add', collection=collection, url=entry['url']))))
        elif favourite:
            contexts.append(('Odebrat z oblíbených', 'RunPlugin({})'.format(self.url('remove_favourite', url=entry['url']))))
        else:
            contexts.append(('Přidat do oblíbených', 'RunPlugin({})'.format(self.url(
                'add_favourite', url=entry['url'], label=entry['title'], image=entry.get('image', ''), kind=entry.get('kind', 'movie')))))
        if self.addon.getSetting('tmdb') == 'true' and entry.get('kind') != 'season':
            contexts.append(('Informace TMDB','RunPlugin({})'.format(self.url('more_info',**params))))
        if self.db.ready and (progress or self.addon.getSetting('history') == 'true') and entry.get('kind') in ('movie','episode'):
            if progress.get('done'):
                try:
                    item.getVideoInfoTag().setPlaycount(1)
                except AttributeError:
                    item.setInfo('video', {'playcount':1})
            contexts.append(('Označit místně jako ' + ('nezhlédnuté' if progress.get('done') else 'zhlédnuté'),
                             'RunPlugin({})'.format(self.url('mark', done=int(not progress.get('done')), **params))))
            if progress and not progress['done']:
                contexts.append(('Odebrat z rozkoukaných','RunPlugin({})'.format(self.url('mark',done=0, **params))))
                contexts.append(('Od začátku','Container.Update({})'.format(self.url('sources',start=1, **params))))
        if self.db.ready:
            contexts.append(('Místní knihovna','RunPlugin({})'.format(self.url('manage',url=entry['url'],
                              label=entry['title'],image=entry.get('image',''),show=entry.get('show',''),year=entry.get('year','')))))
        auto = action == 'sources' and self.addon.getSetting('automatic') == 'true'
        if auto:
            item.setProperty('IsPlayable','true')
            contexts.append(('Vybrat ručně','Container.Update({})'.format(self.url(action, **params))))
            action = 'auto'
        item.addContextMenuItems(contexts)
        xbmcplugin.addDirectoryItem(self.handle, self.url(action, **params), item, not auto)

    def more_info(self,url,label,image='',show='',year='',plot=''):
        if not metadata.APPROVED:
            return xbmcgui.Dialog().ok('O zdroji TMDB','Integrace čeká na ověření podmínek a loga.\n'+metadata.NOTICE)
        if self.addon.getSetting('tmdb') != 'true':
            return
        entry = media.details(url,label,image,show=show,year=year)
        data = metadata.lookup(self.db,entry,self.addon.getSetting('tmdb_token'))
        if not data:
            return self.notify('Chybí nastavení, údaje nebo jednoznačná shoda TMDB.')
        lines = [data.get('name') or label, data.get('plot','')]
        for title,field in [('Hodnocení','rating'),('Minuty','runtime'),('Premiéra','date'),('Režie','directors'),
                            ('Hrají','cast'),('Země','country'),('Žánry','genres'),('Upoutávka','trailer'),
                            ('Podobné (bez ověření dostupnosti)','similar')]:
            value = data.get(field)
            if value:
                lines.append(title+' — '+(', '.join(filter(None,value)) if isinstance(value,list) else str(value)))
        xbmcgui.Dialog().textviewer('TMDB','\n'.join(lines+[metadata.NOTICE]))

    def sync(self, toggle=''):
        account = episodes.consent(self.db,self.addon)
        if toggle:
            if account:
                self.db.remove('state','sync')
                for k,_ in episodes.pending(self.db, account):
                    self.db.remove('pending',k)
                self.notify('Synchronizace vypnuta')
                return
            self.ensure_account(site='series')
            if self.addon.getSetting('history') != 'true':
                raise bombuj.BombujError('Nejprve zapněte místní historii')
            if xbmcgui.Dialog().yesno(TITLE,'Odesílat nově dokončené díly do historie tohoto účtu?'):
                self.db.put('state','sync',{'account':database.scope(self.addon.getSetting('username'))})
                self.notify('Synchronizace zapnuta pro tento účet')
            return
        if account:
            episodes.drain(self.db,account,lambda:self.ensure_account(site='series'),
                           lambda:episodes.consent(self.db,self.addon)==account and not self.catalog.cancel(),
                           self.session.add_to_collection)

    def fresh(self):
        slugs = {k.split(':')[1] for k,v in self.db.rows('favourite') if k.startswith('tvshow:')}
        rows,_ = self.catalog.listing(bombuj.SERIES+'/?page=1',kind='episode',section='nove')
        count = 0
        for row in rows:
            key = media.identify(row['url'])[0]
            if key.split(':')[1] in slugs and not self.db.get('progress',key,{}).get('done'):
                self.entry(row)
                count += 1
        if not count:
            self.notify('V posledních novinkách nejsou nové díly místních oblíbených.')
        self.finish()

    def recent(self, mode='continue'):
        count = 0
        for _, record in self.db.rows('progress'):
            if mode != 'history' and (record['done'] or (mode == 'series' and record['item']['kind'] != 'episode')):
                continue
            self.entry(dict(record['item'], history=True))
            count += 1
        if not count:
            self.notify('Historie je prázdná. Automatické ukládání lze zapnout v nastavení.')
        self.finish()

    def mark(self, url, label, done, image='', show='', year='', plot=''):
        history.reset(self.db, media.details(url,label,image,show=show,year=year), done == '1')
        xbmc.executebuiltin('Container.Refresh')

    def root(self):
        xbmcplugin.setPluginCategory(self.handle, TITLE)
        if self.db.warning:
            self.notify(self.db.warning, True)
        for label,action in [('Pokračovat ve sledování','recent'),('Hledat','find'),('Filmy','movies'),
                             ('Seriály','series'),('Moje knihovna','library'),('Můj účet','account'),
                             ('Nastavení','options'),('Diagnostika','diagnostics')]:
            self.folder(label,action)
        self.finish()

    def library(self):
        self.folder('Oblíbené filmy · místní','local',group='favourite',kind='movie')
        self.folder('Oblíbené seriály · místní','local',group='favourite',kind='tvshow')
        self.folder('Zhlédnout později · místní','local')
        self.folder('Historie sledování · místní','recent',mode='history')
        self.folder('Místní oblíbené','favourites')
        self.folder('Vlastní seznamy','lists')
        if self.addon.getSetting('account_enabled')=='true':
            for key,(title,_) in COLLECTIONS.items():
                self.folder(title+' · web','account_list',collection=key)
        self.folder('Export místních dat','portable',mode='export')
        self.folder('Import místních dat','portable',mode='import')
        self.finish()

    def diagnostics(self, op=''):
        diagnostics.screen(self,op)

    def options(self):
        self.folder('Nastavení doplňku', 'settings')
        self.folder('Smazat historii hledání','erase')
        self.folder('Nastavení ResolveURL', 'resolver_settings')
        self.finish()

    def account_folders(self, site):
        if self.addon.getSetting('account_enabled') == 'true':
            try:
                self.ensure_account(site=site)
            except bombuj.BombujError as exc:
                self.notify(str(exc), error=True)
            else:
                for collection, (title, _url) in COLLECTIONS.items():
                    if collection_site(collection) == site:
                        title = 'Oblíbené' if collection in ('favourites', 'series_favourites') else title
                        self.folder(title, 'account_list', collection=collection)

    def ensure_account(self, force=False, site='films'):
        if self.addon.getSetting('account_enabled') != 'true':
            raise LoginError('Zapněte účet Bombuj a vyplňte e-mail a heslo v nastavení')
        identity = (site, self.addon.getSetting('username'))
        self._authenticated_name = identity[1]
        if self._account_checked.get(identity, 0) <= time.monotonic() or force:
            self._account_checked.clear()
            options = {'site': site} if site == 'series' else {}
            ok = False
            try:
                self.session.ensure(identity[1], self.addon.getSetting('password'), force=force, **options)
                ok = True
            finally:
                if self.db.ready:
                    self.db.put('state',site,dict(account=database.scope(identity[1]),ok=ok,at=time.time()))
            self._account_checked[identity] = time.monotonic() + 30

    def account_list(self, collection, url=None):
        if collection not in COLLECTIONS:
            raise LoginError('Neznámý osobní seznam')
        site = collection_site(collection)
        self.ensure_account(site=site)
        try:
            entries, next_page = self.session.collection(collection, url)
        except SessionExpired:
            self.ensure_account(force=True, site=site)
            entries, next_page = self.session.collection(collection, url)
        title = COLLECTIONS[collection][0]
        xbmcplugin.setPluginCategory(self.handle, title)
        xbmcplugin.setContent(self.handle, {'movie': 'movies', 'tvshow': 'tvshows', 'episode': 'episodes'}[COLLECTION_KINDS[collection]])
        for entry in entries:
            if collection == 'series_history':
                entry['history'] = True
                entry['prefix'] = 'Zhlédnuto na webu'
            self.entry(entry)
        if next_page:
            self.folder('Další stránka', 'account_list', collection=collection, url=next_page)
        if not entries:
            self.notify('Tento seznam na webu je prázdný')
        self.finish()

    def account_add(self, collection, url):
        if collection not in COLLECTIONS:
            raise LoginError('Neznámý osobní seznam')
        site = collection_site(collection)
        self.ensure_account(site=site)
        try:
            added = self.session.add_to_collection(collection, url)
        except SessionExpired:
            self.ensure_account(force=True, site=site)
            added = self.session.add_to_collection(collection, url)
        title = COLLECTIONS[collection][0]
        self.notify('Přidáno do seznamu: ' + title.lower() if added else 'Položka již je v seznamu: ' + title.lower())
        xbmc.executebuiltin('Container.Refresh')

    def account_remove(self, collection, url):
        site = collection_site(collection)
        self.ensure_account(site=site)
        try:
            removed = self.session.remove_from_collection(collection, url)
        except SessionExpired:
            self.ensure_account(force=True, site=site)
            removed = self.session.remove_from_collection(collection, url)
        title = COLLECTIONS[collection][0]
        self.notify('Odebráno ze seznamu: ' + title.lower() if removed else 'Položka již není v seznamu: ' + title.lower())
        xbmc.executebuiltin('Container.Refresh')

    def movies(self):
        xbmcplugin.setPluginCategory(self.handle, 'Filmy')
        self.account_folders('films')
        for label, sort in (('Nejnovější', 'id'), ('Populární dnes', 'todayviews'),
                            ('Nejlépe hodnocené', 'hodnotenie'), ('Nejsledovanější', 'views')):
            url = bombuj.FILMS + '/zanre/obr/all.php?' + urlencode({'page': 1, 'sort': sort, 'title': self._film_language(), 'zaner': 'all'})
            self.folder(label, 'listing', url=url, kind='movie', label=label)
        self.folder('Žánry', 'genres')
        self.folder('Rok vydání · na stránce','advanced',mode='year')
        self.folder('Pokročilé filtrování · na stránce','advanced')
        self.folder('Seřadit podle roku','listing',url=bombuj.FILM_LIST.replace('sort=id','sort=year').replace('title=1','title='+self._film_language()),kind='movie',label='Podle roku')
        self.folder('Hledat film', 'find', scope='movie')
        self.finish()

    def _film_language(self):
        return {'dabing': '2', 'titulky': '3'}.get(self.addon.getSetting('language_filter').lower(), '1')

    def series(self):
        xbmcplugin.setPluginCategory(self.handle, 'Seriály')
        self.account_folders('series')
        language = {'dabing': '3', 'titulky': '2'}.get(self.addon.getSetting('language_filter').lower(), '')
        home = bombuj.SERIES + '/?' + urlencode({'page': 1, 'type': language})
        self.folder('Nejnovější epizody', 'listing', url=home, kind='episode', section='nove', label='Nejnovější epizody')
        self.folder('Rozkoukané seriály','recent',mode='series')
        self.folder('Nové díly oblíbených seriálů · místní','fresh')
        self.folder('Nejsledovanější', 'listing', url=bombuj.SERIES + '/', kind='tvshow', section='top-celkovo', label='Nejsledovanější seriály')
        self.folder('Všechny seriály', 'listing', url=bombuj.SERIES_LIST, kind='tvshow', label='Všechny seriály')
        self.folder('Hledat seriál', 'find', scope='tvshow')
        self.finish()

    def listing(self, url, label=TITLE, kind=None, section=None):
        xbmcplugin.setPluginCategory(self.handle, label)
        xbmcplugin.setContent(self.handle, {'movie': 'movies', 'tvshow': 'tvshows', 'episode': 'episodes'}.get(kind, 'videos'))
        entries, next_page = self.catalog.listing(url, kind=kind or None, section=section or None)
        for entry in entries:
            self.entry(entry)
        if next_page:
            self.folder('Další stránka', 'listing', url=next_page, label=label, kind=kind or '', section=section or '')
        if not entries:
            self.notify('V této sekci nejsou žádné položky')
        self.finish()

    def genres(self):
        xbmcplugin.setPluginCategory(self.handle, 'Žánry filmů')
        for category in self.catalog.genres():
            parts = urlsplit(category['url'])
            query = dict(parse_qsl(parts.query))
            query['title'] = self._film_language()
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ''))
            self.folder(category['title'], 'listing', url=url, kind='movie', label=category['title'])
        self.finish()

    def seasons(self, url, label='', image=''):
        seasons, detail = self.catalog.seasons(url)
        xbmcplugin.setPluginCategory(self.handle, label or detail['title'])
        xbmcplugin.setContent(self.handle, 'seasons')
        for season in seasons:
            season.update(show=label or detail['title'], image=image or detail['image'], plot=detail['plot'])
            self.entry(season)
        if not seasons:
            self.notify('Pro tento seriál nejsou dostupné série')
        self.finish()

    def episodes(self, url, label='', image='', show=''):
        xbmcplugin.setPluginCategory(self.handle, label)
        xbmcplugin.setContent(self.handle, 'episodes')
        entries, _next = self.catalog.listing(url, kind='episode')
        for entry in entries:
            entry['image'] = entry['image'] or image
            entry['show'] = entry.get('show') or show
            self.entry(entry)
        if _next:
            self.folder('Další stránka', 'episodes', url=_next, label=label, image=image, show=show)
        if not entries:
            self.notify('Pro tuto sérii nejsou dostupné epizody')
        self.finish()

    def find(self, scope='all'):
        if self.addon.getSetting('remember_search') != 'true' or not self.db.ready:
            return self.search(scope=scope)
        self.folder('Nové hledání','search',scope=scope)
        for key,row in self.db.rows('search',30):
            if scope == 'all' or scope == row['scope']:
                label = {'movie':'Filmy','tvshow':'Seriály','all':'Vše'}[row['scope']]
                item = xbmcgui.ListItem(label=label+' · '+row['query'])
                item.addContextMenuItems([('Smazat dotaz','RunPlugin({})'.format(self.url('erase',key=key)))])
                xbmcplugin.addDirectoryItem(self.handle,self.url('search',**row),item,True)
        self.folder('Smazat historii hledání','erase')
        self.finish()

    def erase(self, key=None):
        if key or xbmcgui.Dialog().yesno(TITLE,'Smazat všechny dotazy?'):
            self.db.remove('search',key)
            xbmc.executebuiltin('Container.Refresh')
        if not key:
            self.finish()

    def advanced(self, mode='all', state=''):
        dialog = xbmcgui.Dialog()
        years = ['Všechny roky']+[str(n) for n in range(date.today().year+1,1899,-1)]
        if state:
            options = json.loads(state)
        else:
            options = dict(urls=[bombuj.FILM_LIST],year='',minimum=0,language='',order='')
            if mode != 'reset':
                idx = filters.pick(dialog,'Rok vydání · na stránce',years)
                options['year'] = years[idx] if idx else ''
            if mode == 'all':
                genres = self.catalog.genres()
                selected = dialog.multiselect('Žánry (nejvýše 3, stačí jeden)',[i['title'] for i in genres])
                if selected is None:
                    raise filters.Cancel()
                if len(selected)>3:
                    raise bombuj.BombujError('Vyberte nejvýše tři žánry')
                if selected:
                    options['urls'] = [genres[i]['url'] for i in selected]
                options['minimum'] = 10*filters.pick(dialog,'Hodnocení od',['Vše']+[str(i*10)+' %' for i in range(1,11)])
                langs = ['Vše','Dabing','Titulky']
                options['language'] = langs[filters.pick(dialog,'Jazyk',langs)]
                options['order'] = ['','year','rating','title'][filters.pick(dialog,'Řazení na stránce',['Původní','Rok','Hodnocení','Název'])]
        if not isinstance(options,dict) or not 1<=len(options['urls'])<=3:
            raise ValueError()
        xbmcplugin.setPluginCategory(self.handle,'Filtr · pouze načtené stránky')
        rows, more = [], []
        self.catalog.filters = json.dumps(options,sort_keys=True)
        for target in options['urls']:
            media.validate('listing',dict(url=target))
            if not urlsplit(target).path.startswith('/zanre/'):
                raise ValueError()
            entries, following = self.catalog.listing(target,kind='movie')
            rows.extend(entries)
            if following:
                more.append(following)
        items = filters.refine(rows,options['year'],options['minimum'],options['language'],options['order'])
        for item in items:
            self.entry(item)
        if not items:
            self.notify('Na načtené stránce žádná shoda. Neznámé údaje filtr vynechá.')
        if more:
            self.folder('Další stránka s filtrem','advanced',state=json.dumps(dict(options,urls=more)))
        self.folder('Zrušit filtry','advanced',mode='reset')
        self.finish()

    def search(self, query=None, scope='all'):
        if query is None:
            query = xbmcgui.Dialog().input('Hledat na Bombuj', type=xbmcgui.INPUT_ALPHANUM)
        if scope not in ('movie','tvshow','all') or len(query or '') > 200:
            raise ValueError()
        if query and not query.strip():
            self.notify('Zadejte název')
        if not query or not query.strip():
            self.finish(False)
            return
        xbmcplugin.setPluginCategory(self.handle, 'Hledání: ' + query)
        xbmcplugin.setContent(self.handle, 'videos')
        entries = self.catalog.search(query.strip(), scope)
        if self.addon.getSetting('remember_search') == 'true' and self.db.ready:
            try:
                filters.remember(self.db,query,scope)
            except ValueError:
                self.notify('Tento dotaz nebude uložen')
        for entry in entries:
            if scope == 'all':
                entry['prefix'] = 'Film' if entry['kind']=='movie' else 'Seriál'
            self.entry(entry)
        if getattr(self.catalog.client, 'search_errors', None):
            self.notify('Nedostupné výsledky pro ' + ', '.join(self.catalog.client.search_errors))
        elif not entries:
            self.notify('Nenalezeny žádné filmy ani seriály')
        self.finish()

    def sources(self, url, label='', image='', show='', year='', plot='', anon='', start='', auto=False):
        sources, detail = self.client.sources(url)
        if self.addon.getSetting('account_enabled') != 'true' and detail.get('kind') == 'movie':
            detail = self.catalog.request('detail',url,lambda:detail)
        xbmcplugin.setPluginCategory(self.handle, label or detail['title'])
        capabilities = SourceFilter(self.client, self._supports_host,
                                    bool(xbmc.getCondVisibility('System.AddonIsEnabled(inputstream.adaptive)')), url)
        shown = 0
        hidden = {'unsupported': 0, 'unavailable': 0, 'inputstream': 0}
        eligible = []
        vip = 0
        for source in sources:
            if source['vip'] and (anon or self.addon.getSetting('hide_vip') == 'true'):
                vip += 1
                continue
            reason = capabilities.reason(source)
            if reason:
                hidden[reason] += 1
                continue
            eligible.append(source)
        prefs = {k:self.addon.getSetting(k) for k in ('audio1','audio2','provider','last_host','quality','maximum')}
        options = choices.rank(eligible,prefs,dict(self.db.rows('health')))
        if auto:
            if not options:
                raise bombuj.BombujError('Žádný dostupný zdroj podle zvolených předvoleb')
            return self.play(options[0]['url'],url,label,image,show,year,plot,anon,start,options=options)
        for source in options:
            height = choices.quality(source)
            name = ' | '.join((source['language'] or 'Jazyk neznámý', source['title'],
                               str(height)+'p' if height else 'Kvalita neznámá'))
            item = xbmcgui.ListItem(label=name)
            entry = media.details(url, label or detail['title'], image or detail['image'], show=show, year=year, plot=detail.get('plot') or plot)
            self._info(item, entry)
            item.setArt({'thumb': image or detail['image'] or self.icon})
            item.setProperty('IsPlayable', 'true')
            item.setContentLookup(False)
            xbmcplugin.addDirectoryItem(self.handle, self.url('play', url=source['url'], referer=url, provider=choices.host(source), audio=choices.audio(source['language']),
                                                             label=entry['title'], image=entry['image'], show=entry.get('show', ''),
                                                             year=year, plot=entry.get('plot', ''), anon=anon, start=start), item, False)
            shown += 1
        if vip or hidden['unsupported'] or hidden['unavailable'] or len(eligible)>len(options):
            self.notify('Skryto — VIP {}, bez podpory {}, nedostupné {}, kvalita {}'.format(vip,hidden['unsupported'],hidden['unavailable'],len(eligible)-len(options)))
        if hidden['inputstream']:
            self.notify('Pro další zdroje zapněte nebo nainstalujte InputStream Adaptive')
        elif sources and not shown:
            self.notify('Pro toto video nejsou dostupné podporované přehrávače')
        elif not sources:
            self.notify('Pro toto video nebyl nalezen žádný zdroj')
        xbmc.log('[plugin.video.bombuj] Sources: shown={}, unsupported={}, unavailable={}, inputstream={}'.format(
            shown, hidden['unsupported'], hidden['unavailable'], hidden['inputstream']), xbmc.LOGDEBUG)
        self.finish()

    @staticmethod
    def _supports_host(domain):
        try:
            import resolveurl
        except ImportError:
            return False
        try:
            # Match HostedMediaFile's registrable-domain lookup for subdomains.
            lookup = '.'.join(domain.split('.')[-2:])
            classes = resolveurl.relevant_resolvers(lookup, include_universal=False, include_external=True)
            # A wildcard/generic resolver alone does not prove host support.
            return any(any(host != '*' and lookup in host.lower() for host in plugin.domains)
                       for plugin in classes)
        except Exception:
            return None

    def _hosted_factory(self):
        try:
            import resolveurl
        except ImportError:
            return None
        return resolveurl.HostedMediaFile

    def play(self, url, referer='', label=TITLE, image='', show='', year='', plot='', anon='', start='', provider='', audio='', options=None):
        try:
            resolver = Resolver(self.client, self._hosted_factory(),
                                choose=lambda labels: xbmcgui.Dialog().select('Vyberte kvalitu', labels),
                                log=self._subtitle_log)
            mode = self.addon.getSetting('sub_mode')
            resolver.subs = mode != 'Vypnuto'
            resolver.budget = history.number(self.addon.getSetting('sub_timeout'),30,1,30)
            if options:
                result, selected = choices.attempt(options, lambda s: resolver.resolve(s['url'],referer),
                                                   self.catalog.cancel, self.addon.getSetting('fallback')=='true')
                provider, audio = choices.host(selected), choices.audio(selected['language'])
            else:
                result = resolver.resolve(url, referer or url)
            if not result:
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
                return
            item = xbmcgui.ListItem(label=label)
            item.setPath(result['url'])
            self._info(item, media.details(referer, label, image, show=show, year=year, plot=plot))
            if image:
                item.setArt({'thumb': image})
            item.setContentLookup(False)
            try:
                if mode != 'Vypnuto':
                    cache = SubtitleCache(self.client, self.profile, self._subtitle_log)
                    cache.autoclean = xbmc.Player().isPlaying() is not True
                    if mode == 'Preferované':
                        cache.codes = [self.addon.getSetting(k) for k in ('sub1','sub2')]
                    progress = xbmcgui.DialogProgress()
                    progress.create(TITLE, 'Příprava titulků. Zrušením přeskočíte titulky.')
                    try:
                        cache.skip = lambda: progress.iscanceled() is True or self.catalog.cancel()
                        subtitle_paths = cache.prepare(result)
                        if subtitle_paths:
                            item.setSubtitles(subtitle_paths)
                    finally:
                        progress.close()
            except Exception:
                self._subtitle_log('Subtitle preparation failed; continuing video playback')
            path = urlsplit(result['url'].split('|', 1)[0]).path.lower()
            mime = result.get('mimetype') or ('application/vnd.apple.mpegurl' if path.endswith('.m3u8') else
                                             'application/dash+xml' if path.endswith('.mpd') else
                                             'video/mp4' if path.endswith('.mp4') else '')
            if mime:
                item.setMimeType(mime)
            if result.get('inputstream') or path.endswith('.mpd') or (path.endswith('.m3u8') and self.addon.getSetting('use_isa') == 'true'):
                try:
                    xbmcaddon.Addon('inputstream.adaptive')
                except RuntimeError as exc:
                    raise bombuj.BombujError('Pro tento stream nainstalujte InputStream Adaptive') from exc
                item.setProperty('inputstream', 'inputstream.adaptive')
                version = str(xbmc.getInfoLabel('System.BuildVersion'))
                match = re.match(r'(\d+)\.(\d+)', version)
                major = int(match[1]) if match else 21
                if match and major == 21 and int(match[2]) >= 90:
                    major = 22
                if major < 22:
                    item.setProperty('inputstream.adaptive.manifest_type', 'mpd' if path.endswith('.mpd') else 'hls')
                if result.get('inputstream'):
                    for key in ('manifest_params', 'stream_params'):
                        if result.get(key):
                            item.setProperty('inputstream.adaptive.' + key, result[key])
                    encoded_headers = urlencode(result.get('http_headers') or {})
                    item.setProperty('inputstream.adaptive.manifest_headers', encoded_headers)
                    item.setProperty('inputstream.adaptive.stream_headers', encoded_headers)
            if self.db.ready and referer and hasattr(xbmc.Player(),'getPlayingItem'):
                try:
                    entry = media.details(referer,label,image,show=show,year=year)
                    track = self.addon.getSetting('history') == 'true'
                    sid = history.ticket(self.db, entry, start=bool(start) or not track, track=track, provider=provider, audio=audio,
                                         advance=self.addon.getSetting('next_mode') in ('Zeptat se','Odpočet'),
                                         account=episodes.consent(self.db,self.addon) if not anon else '')
                    item.setProperty('bombuj.session', sid)
                except (bombuj.BombujError, ValueError):
                    pass
            xbmcplugin.setResolvedUrl(self.handle, True, item)
        except bombuj.BombujError as exc:
            self.notify(str(exc), error=True)
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())

    @staticmethod
    def _subtitle_log(message):
        xbmc.log('[plugin.video.bombuj] ' + message, xbmc.LOGDEBUG)

    def run(self, query):
        if len(query)>32768:
            self.notify('Příliš dlouhá adresa', True)
            return self.finish(False)
        params = dict(parse_qsl(query))
        action = params.pop('action', 'root')
        routes = {'library':self.library,'diagnostics':self.diagnostics,'options':self.options,
                  'account':self.account,'forget':self.forget,'local':self.local,'manage':self.manage,
                  'transfer':self.transfer,'portable':self.portable,'lists':self.lists,'more_info': self.more_info,'advanced':self.advanced,'find':self.find,'erase':self.erase,'sync':self.sync,'fresh':self.fresh,'auto': lambda **kw: self.sources(auto=True,**kw), 'recent': self.recent, 'mark': self.mark, 'root': self.root, 'movies': self.movies, 'series': self.series,
                  'listing': self.listing, 'genres': self.genres, 'seasons': self.seasons,
                  'episodes': self.episodes, 'sources': self.sources, 'search': self.search,
                  'play': self.play, 'account_list': self.account_list, 'account_add': self.account_add,
                  'account_remove': self.account_remove}
        try:
            media.validate(action,params)
            if action not in ('login', 'logout') and self.addon.getSetting('account_enabled') != 'true' and (self.session.has_identity or self.client.owner):
                self.session.logout()
                if self.db.ready:
                    self.db.remove('state','sync')
                    self.db.remove('pending')
            if params.get('year') and not re.fullmatch('[0-9]{4}', params['year']):
                raise bombuj.BombujError('Neplatný rok')
            if action in ('sources','play','auto') and self.addon.getSetting('account_enabled') != 'true':
                if not self._injected:
                    self.client = self.catalog.client
            if action in ('sources', 'play', 'auto') and self.addon.getSetting('account_enabled') == 'true':
                detail = params.get('referer') or params.get('url', '')
                if not params.get('anon'):
                    try:
                        self.ensure_account(site='series' if urlsplit(detail).hostname == 'serialy.bombuj.si' else 'films')
                    except bombuj.BombujError:
                        params['anon'] = '1'
                        self.notify('Účet nedostupný. Používám veřejné zdroje.')
                if params.get('anon'):
                    media.identify(detail)
                    if '/login/' in urlsplit(params['url']).path:
                        raise bombuj.BombujError('Soukromá stránka vyžaduje účet')
                    self.client = bombuj.Client()
                    self.client.cancel = self.catalog.cancel
                    if action == 'play':
                        public, _ = self.client.sources(detail)
                        if not any(not row['vip'] and row['url']==params['url'] for row in public):
                            raise bombuj.BombujError('Vyberte znovu dostupný veřejný přehrávač')
            if not self.db.ready and action in ('lists','local','manage','mark','sync','transfer','portable'):
                raise bombuj.BombujError(self.db.warning)
            if action == 'refresh':
                self.db.remove('cache')
                xbmc.executebuiltin('Container.Refresh')
                self.notify('Mezipaměť katalogu vyčištěna')
                self.finish()
            elif action in ('account_add','account_remove'):
                dlg = xbmcgui.DialogProgress()
                dlg.create(TITLE,'Ověřuji osobní seznam')
                old = self.client.cancel
                self.client.cancel = lambda: old() or dlg.iscanceled() is True
                try:
                    routes[action](**params)
                finally:
                    self.client.cancel = old
                    dlg.close()
            elif action in routes:
                routes[action](**params)
                if action == 'sync' and params.get('toggle'):
                    self.finish()
            elif action == 'settings':
                self.addon.openSettings()
                xbmc.executebuiltin('Container.Refresh')
                self.finish()
            elif action == 'login':
                self.addon.setSetting('account_enabled', 'true')
                self.ensure_account(force=True)
                self.notify('Přihlášení k Bombuj bylo ověřeno')
                xbmc.executebuiltin('Container.Refresh')
            elif action == 'logout':
                self.addon.setSetting('account_enabled', 'false')
                self.session.logout()
                if self.db.ready:
                    self.db.remove('state','sync')
                    self.db.remove('pending')
                    for site in ('films','series'):
                        self.db.remove('state',site)
                self._account_checked.clear()
                self.notify('Odhlášeno z Bombuj')
                if self.handle >= 0:
                    self.finish()
                xbmc.executebuiltin('Container.Refresh')
            elif action == 'resolver_settings':
                try:
                    xbmcaddon.Addon('script.module.resolveurl').openSettings()
                except RuntimeError:
                    self.notify('ResolveURL není nainstalován. Postup instalace najdete v README doplňku.', error=True)
                self.finish()
            elif action == 'favourites':
                xbmcplugin.setPluginCategory(self.handle, 'Oblíbené v doplňku')
                items = self.favourites.all()
                if not items:
                    self.notify('Zatím nemáte místní oblíbené')
                for entry in items:
                    self.entry(entry, favourite=True)
                self.finish()
            elif action == 'add_favourite':
                if not bombuj.site_url(params.get('url', '')):
                    raise bombuj.BombujError('Neplatná položka oblíbených')
                self.db.add({'url': params['url'], 'title': params.get('label', TITLE),
                                     'image': params.get('image', ''), 'kind': params.get('kind', 'movie')})
                self.notify('Přidáno do oblíbených')
            elif action == 'remove_favourite':
                self.db.discard(params['url'])
                xbmc.executebuiltin('Container.Refresh')
            else:
                raise bombuj.BombujError('Neznámá položka menu')
        except filters.Cancel:
            self.finish(False)
        except (ValueError, KeyError, TypeError, IndexError, RecursionError, AttributeError):
            self.notify('Neplatné parametry nebo odpověď webu', True)
            if action in ('play','auto'):
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            else:
                self.finish(False)
        except (bombuj.BombujError, OSError) as exc:
            # Avoid logging full URLs: players may put authentication in them.
            xbmc.log('[plugin.video.bombuj] {}: {}'.format(action if action in routes else 'plugin', type(exc).__name__), xbmc.LOGERROR)
            self.notify(str(exc) if isinstance(exc, bombuj.BombujError) else 'Data doplňku se nepodařilo uložit', error=True)
            if action in ('play','auto'):
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            elif action not in ('add_favourite', 'remove_favourite', 'login', 'logout', 'account_add', 'account_remove'):
                self.finish(False)


if __name__ == '__main__':
    App(sys.argv[0], sys.argv[1]).run(sys.argv[2][1:] if len(sys.argv) > 2 else '')
