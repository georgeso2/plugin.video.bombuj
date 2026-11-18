# -*- coding: utf-8 -*-
"""Kodi entry point for the standalone Bombuj video add-on."""
import os
import re
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from resources.lib import bombuj
from resources.lib.playback import Resolver
from resources.lib.source_support import SourceFilter
from resources.lib.subtitles import SubtitleCache
from resources.lib.storage import Favourites
from resources.lib.auth import COLLECTIONS, COLLECTION_KINDS, LoginError, Session, SessionExpired, collection_site


TITLE = 'Bombuj'


class App:
    def __init__(self, base_url, handle, addon=None, client=None):
        self.base_url, self.handle = base_url, int(handle)
        self.addon = addon or xbmcaddon.Addon()
        self.profile = xbmcvfs.translatePath(self.addon.getAddonInfo('profile'))
        self.client = client or bombuj.Client(self.profile)
        self.favourites = Favourites(self.profile)
        self.session = Session(self.client, self.profile)
        self._account_checked = set()
        self.icon = os.path.join(self.addon.getAddonInfo('path'), 'icon.png')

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
            item.setInfo('video', info)

    def entry(self, entry, favourite=False):
        label = entry['title']
        if self.addon.getSetting('show_language') != 'false' and entry.get('language'):
            label += ' [COLOR=gray]({})[/COLOR]'.format(entry['language'])
        item = xbmcgui.ListItem(label=label)
        self._info(item, entry)
        item.setArt({'thumb': entry.get('image') or self.icon, 'icon': entry.get('image') or self.icon})
        action = 'seasons' if entry.get('kind') == 'tvshow' else 'sources'
        if entry.get('kind') == 'season':
            action = 'episodes'
        params = {'url': entry['url'], 'label': entry['title'], 'image': entry.get('image', '')}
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
        item.addContextMenuItems(contexts)
        xbmcplugin.addDirectoryItem(self.handle, self.url(action, **params), item, True)

    def root(self):
        xbmcplugin.setPluginCategory(self.handle, TITLE)
        self.folder('Filmy', 'movies')
        self.folder('Seriály', 'series')
        self.folder('Hledat', 'search')
        if self.addon.getSetting('account_enabled') != 'true':
            self.folder('Oblíbené v doplňku', 'favourites')
        self.folder('Nastavení', 'settings')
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
        if site not in self._account_checked or force:
            options = {'site': site} if site == 'series' else {}
            self.session.ensure(self.addon.getSetting('username'), self.addon.getSetting('password'), force=force, **options)
            self._account_checked.add(site)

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
        for label, sort in (('Nejnovější', 'id'), ('Nejlépe hodnocené', 'hodnotenie'),
                            ('Nejsledovanější dnes', 'todayviews'), ('Nejsledovanější celkově', 'views'), ('Podle roku', 'year')):
            url = bombuj.FILMS + '/zanre/obr/all.php?' + urlencode({'page': 1, 'sort': sort, 'title': self._film_language(), 'zaner': 'all'})
            self.folder(label, 'listing', url=url, kind='movie', label=label)
        self.folder('Žánry', 'genres')
        self.folder('Hledat film', 'search', scope='movie')
        self.finish()

    def _film_language(self):
        return {'dabing': '2', 'titulky': '3'}.get(self.addon.getSetting('language_filter').lower(), '1')

    def series(self):
        xbmcplugin.setPluginCategory(self.handle, 'Seriály')
        self.account_folders('series')
        language = {'dabing': '3', 'titulky': '2'}.get(self.addon.getSetting('language_filter').lower(), '')
        home = bombuj.SERIES + '/?' + urlencode({'page': 1, 'type': language})
        self.folder('Nejnovější epizody', 'listing', url=home, kind='episode', section='nove', label='Nejnovější epizody')
        self.folder('Všechny seriály', 'listing', url=bombuj.SERIES_LIST, kind='tvshow', label='Všechny seriály')
        self.folder('Nejsledovanější seriály', 'listing', url=bombuj.SERIES + '/', kind='tvshow', section='top-celkovo', label='Nejsledovanější seriály')
        self.folder('Hledat seriál', 'search', scope='tvshow')
        self.finish()

    def listing(self, url, label=TITLE, kind=None, section=None):
        xbmcplugin.setPluginCategory(self.handle, label)
        xbmcplugin.setContent(self.handle, {'movie': 'movies', 'tvshow': 'tvshows', 'episode': 'episodes'}.get(kind, 'videos'))
        entries, next_page = self.client.listing(url, kind=kind or None, section=section or None)
        for entry in entries:
            self.entry(entry)
        if next_page:
            self.folder('Další stránka', 'listing', url=next_page, label=label, kind=kind or '', section=section or '')
        if not entries:
            self.notify('V této sekci nejsou žádné položky')
        self.finish()

    def genres(self):
        xbmcplugin.setPluginCategory(self.handle, 'Žánry filmů')
        for category in self.client.genres():
            parts = urlsplit(category['url'])
            query = dict(parse_qsl(parts.query))
            query['title'] = self._film_language()
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ''))
            self.folder(category['title'], 'listing', url=url, kind='movie', label=category['title'])
        self.finish()

    def seasons(self, url, label='', image=''):
        seasons, detail = self.client.seasons(url)
        xbmcplugin.setPluginCategory(self.handle, label or detail['title'])
        xbmcplugin.setContent(self.handle, 'seasons')
        for season in seasons:
            season.update(image=image or detail['image'], plot=detail['plot'])
            self.entry(season)
        if not seasons:
            self.notify('Pro tento seriál nejsou dostupné série')
        self.finish()

    def episodes(self, url, label='', image=''):
        xbmcplugin.setPluginCategory(self.handle, label)
        xbmcplugin.setContent(self.handle, 'episodes')
        entries, _next = self.client.listing(url, kind='episode')
        for entry in entries:
            entry['image'] = entry['image'] or image
            self.entry(entry)
        if not entries:
            self.notify('Pro tuto sérii nejsou dostupné epizody')
        self.finish()

    def search(self, query=None, scope='all'):
        if query is None:
            query = xbmcgui.Dialog().input('Hledat na Bombuj', type=xbmcgui.INPUT_ALPHANUM)
        if not query or not query.strip():
            self.finish(False)
            return
        xbmcplugin.setPluginCategory(self.handle, 'Hledání: ' + query)
        xbmcplugin.setContent(self.handle, 'videos')
        entries = self.client.search(query.strip(), scope)
        for entry in entries:
            self.entry(entry)
        if not entries:
            self.notify('Nenalezeny žádné filmy ani seriály')
        self.finish()

    def sources(self, url, label='', image=''):
        sources, detail = self.client.sources(url)
        xbmcplugin.setPluginCategory(self.handle, label or detail['title'])
        capabilities = SourceFilter(self.client, self._supports_host,
                                    bool(xbmc.getCondVisibility('System.AddonIsEnabled(inputstream.adaptive)')), url)
        shown = 0
        hidden = {'unsupported': 0, 'unavailable': 0, 'inputstream': 0}
        for source in sources:
            if source['vip'] and self.addon.getSetting('hide_vip') == 'true':
                continue
            reason = capabilities.reason(source)
            if reason:
                hidden[reason] += 1
                continue
            name = ' | '.join(part for part in (source['language'], source['title']) if part)
            item = xbmcgui.ListItem(label=name)
            entry = dict(detail, title=label or detail['title'])
            self._info(item, entry)
            item.setArt({'thumb': image or detail['image'] or self.icon})
            item.setProperty('IsPlayable', 'true')
            item.setContentLookup(False)
            xbmcplugin.addDirectoryItem(self.handle, self.url('play', url=source['url'], referer=url,
                                                             label=entry['title'], image=image or detail['image']), item, False)
            shown += 1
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

    def play(self, url, referer='', label=TITLE, image=''):
        try:
            resolver = Resolver(self.client, self._hosted_factory(),
                                choose=lambda labels: xbmcgui.Dialog().select('Vyberte kvalitu', labels),
                                log=self._subtitle_log)
            result = resolver.resolve(url, referer or url)
            if not result:
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
                return
            item = xbmcgui.ListItem(label=label)
            item.setPath(result['url'])
            self._info(item, {'title': label, 'kind': 'movie'})
            if image:
                item.setArt({'thumb': image})
            item.setContentLookup(False)
            try:
                subtitle_paths = SubtitleCache(self.client, self.profile, self._subtitle_log).prepare(result)
                if subtitle_paths:
                    item.setSubtitles(subtitle_paths)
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
            xbmcplugin.setResolvedUrl(self.handle, True, item)
        except bombuj.BombujError as exc:
            self.notify(str(exc), error=True)
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())

    @staticmethod
    def _subtitle_log(message):
        xbmc.log('[plugin.video.bombuj] ' + message, xbmc.LOGDEBUG)

    def run(self, query):
        params = dict(parse_qsl(query))
        action = params.pop('action', 'root')
        routes = {'root': self.root, 'movies': self.movies, 'series': self.series,
                  'listing': self.listing, 'genres': self.genres, 'seasons': self.seasons,
                  'episodes': self.episodes, 'sources': self.sources, 'search': self.search,
                  'play': self.play, 'account_list': self.account_list, 'account_add': self.account_add,
                  'account_remove': self.account_remove}
        try:
            if action not in ('login', 'logout') and self.addon.getSetting('account_enabled') != 'true' and self.session.has_identity:
                self.session.logout()
            if action in ('sources', 'play') and self.addon.getSetting('account_enabled') == 'true':
                self.ensure_account(site='series' if urlsplit(params.get('referer') or params.get('url', '')).hostname == 'serialy.bombuj.si' else 'films')
            if action in routes:
                routes[action](**params)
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
                self._account_checked.clear()
                self.notify('Odhlášeno z Bombuj')
                xbmc.executebuiltin('Container.Refresh')
            elif action == 'resolver_settings':
                try:
                    xbmcaddon.Addon('script.module.resolveurl').openSettings()
                except RuntimeError:
                    self.notify('ResolveURL není nainstalován. Postup instalace najdete v README doplňku.', error=True)
                self.finish()
            elif action == 'favourites':
                xbmcplugin.setPluginCategory(self.handle, 'Oblíbené v doplňku')
                for entry in self.favourites.all():
                    self.entry(entry, favourite=True)
                self.finish()
            elif action == 'add_favourite':
                if not bombuj.site_url(params.get('url', '')):
                    raise bombuj.BombujError('Neplatná položka oblíbených')
                self.favourites.add({'url': params['url'], 'title': params.get('label', TITLE),
                                     'image': params.get('image', ''), 'kind': params.get('kind', 'movie')})
                self.notify('Přidáno do oblíbených')
            elif action == 'remove_favourite':
                self.favourites.remove(params['url'])
                xbmc.executebuiltin('Container.Refresh')
            else:
                raise bombuj.BombujError('Neznámá položka menu')
        except (bombuj.BombujError, OSError) as exc:
            # Avoid logging full URLs: players may put authentication in them.
            xbmc.log('[plugin.video.bombuj] {}: {}'.format(action, type(exc).__name__), xbmc.LOGERROR)
            self.notify(str(exc) if isinstance(exc, bombuj.BombujError) else 'Data doplňku se nepodařilo uložit', error=True)
            if action == 'play':
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            elif action not in ('add_favourite', 'remove_favourite', 'login', 'logout', 'account_add', 'account_remove'):
                self.finish(False)


if __name__ == '__main__':
    App(sys.argv[0], sys.argv[1]).run(sys.argv[2][1:] if len(sys.argv) > 2 else '')
