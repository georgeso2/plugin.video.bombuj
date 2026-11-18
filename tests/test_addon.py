import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib import bombuj
from resources.lib.playback import Resolver, embed_sources, media_sources
from resources.lib.storage import Favourites


MOVIE = bombuj.FILMS + '/online-film-test-2026'
SHOW = bombuj.SERIES + '/serial-test'
EPISODE = bombuj.SERIES + '/serial/test-2x3'
SEASON = bombuj.SERIES + '/epizody/ajax2.php?url=test&seria=2'
WRAPPER = bombuj.FILMS + '/prehravace_final/player.php?id=1'
EMBED = 'https://streamtape.com/e/abc123/'
VIDEO = 'https://cdn.example/movie.mp4?token=current'
CATALOGUE = '''<html><a href="/online-film-ad"><img src="/images/slide/ad.png"></a>
<ul class="cbp-rfgrid"><li><a href="/online-film-test-2026"><img src="/images/covers/all/test.jpg">
<div>Test movie</div><div class="movietype">CZ</div><div class="moviecsfd">85%</div></a></li></ul>
<a href="?page=2&amp;sort=id&amp;title=1&amp;zaner=all">2</a></html>'''
SOURCES = '''<div><div><img src="/images/flag/cz.svg">CZ DABING</div><ul>
<li link="/prehravace_final/player.php?id=1">STREAMTAPE.COM - PREHRÁVAČ ZADARMO</li>
<li link="/prehravace_final/player.php?id=2">VOE.SX - VIP</li></ul></div>
<div><div><img src="/images/flag/en.svg">EN + titulky</div><ul>
<li link="/prehravace_final/player.php?id=3">byse.sx</li></ul></div>'''
DETAIL = '<meta property="og:title" content="Test movie | online film"><meta name="description" content="Plot &amp; detail">'
AJAX = '''<script>$.ajax({url: 'prehravace_ajax.php', method:'GET', data: {
url: 'test-2026', imdb_id: 'tt123', name: 'Test movie', hmd: ''}, success:function(x){}})</script>'''


class ParserTests(unittest.TestCase):
    def test_catalogue_deduplicates_title_cover_and_preserves_language(self):
        entries, next_page = bombuj.parse_listing(CATALOGUE, bombuj.FILM_LIST, kind='movie')
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['title'], 'Test movie')
        self.assertEqual(entries[0]['url'], MOVIE)
        self.assertEqual(entries[0]['language'], 'Čeština')
        self.assertEqual(entries[0]['year'], 2026)
        self.assertEqual(parse_qs(urlsplit(next_page).query)['page'], ['2'])

    def test_same_series_image_and_title_links_merge(self):
        text = '<a href="/serial-test"><img src="/images/covers/test.jpg"></a><a href="/serial-test"><b>The title</b></a>'
        entries, _ = bombuj.parse_listing(text, bombuj.SERIES_LIST, kind='tvshow')
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['title'], 'The title')
        self.assertTrue(entries[0]['image'].endswith('/test.jpg'))

    def test_sections_have_independent_pagination(self):
        text = '<div id="top"><a href="/serial-test">Test</a></div><div id="nove"><a href="/?page=2">2</a></div>'
        _entries, next_page = bombuj.parse_listing(text, bombuj.SERIES + '/', kind='tvshow', section='top')
        self.assertEqual(next_page, '')

    def test_directory_index_pagination(self):
        text = '<a href="index.php?page=2&amp;sort=id">2</a>'
        _entries, next_page = bombuj.parse_listing(text, bombuj.SERIES_LIST)
        self.assertIn('/podla-zanru/index.php?page=2', next_page)

    def test_seasons_sorted_and_episode_ids_parsed(self):
        text = '<a href="/epizody/ajax2.php?url=test&amp;seria=2">Séria 2</a><a href="/epizody/ajax2.php?url=test&amp;seria=1">Séria 1</a>'
        self.assertEqual([item['season'] for item in bombuj.parse_seasons(text, SHOW)], [1, 2])
        entries, _ = bombuj.parse_listing('<a href="/serial/test-2x3">3. Časť CZ dabing</a>', SEASON, kind='episode')
        self.assertEqual((entries[0]['season'], entries[0]['episode']), (2, 3))
        self.assertEqual(entries[0]['url'], EPISODE)

    def test_language_groups_vip_and_html_entities(self):
        sources = bombuj.parse_sources(SOURCES, MOVIE)
        self.assertEqual(len(sources), 3)
        self.assertEqual([item['language'] for item in sources], ['Český dabing', 'Český dabing', 'Anglicky s titulky'])
        self.assertTrue(sources[1]['vip'])
        self.assertEqual(sources[0]['title'], 'Streamtape.com - přehrávač zdarma')
        self.assertEqual(sources[1]['title'], 'Voe.sx - vip')
        self.assertEqual(sources[0]['url'], WRAPPER)

    def test_detail_and_genre_options(self):
        detail = bombuj.parse_detail(DETAIL, MOVIE)
        self.assertEqual(detail['title'], 'Test movie')
        self.assertEqual(detail['plot'], 'Plot & detail')
        genres = bombuj.parse_genres('<select><option value="/zanre/obr/index.php?zaner=Akční">AKČNÉ</option></select>', bombuj.FILMS)
        self.assertEqual(genres[0]['title'], 'Akční')
        self.assertEqual(parse_qs(urlsplit(genres[0]['url']).query)['zaner'], ['Akční'])

    def test_ajax_parameters_are_read_without_executing_script(self):
        url = bombuj.ajax_sources(AJAX, MOVIE)
        self.assertEqual(parse_qs(urlsplit(url).query)['imdb_id'], ['tt123'])
        self.assertTrue(url.startswith(bombuj.FILMS + '/prehravace_ajax.php?'))

    def test_non_catalogue_links_are_not_listed(self):
        text = '<a href="https://ads.example/online-film-ad">Ad</a><a href="javascript:alert(1)">Ad</a>'
        self.assertEqual(bombuj.parse_listing(text, MOVIE)[0], [])


class ClientTests(unittest.TestCase):
    def test_movie_source_menu_loaded_from_ajax(self):
        client = bombuj.Client()
        with patch.object(client, 'fetch', side_effect=[(DETAIL + AJAX, MOVIE), (SOURCES, MOVIE)]) as fetch:
            sources, detail = client.sources(MOVIE)
        self.assertEqual(len(sources), 3)
        self.assertEqual(detail['title'], 'Test movie')
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args.kwargs['referer'], MOVIE)

    def test_search_uses_post_on_both_site_endpoints(self):
        client = bombuj.Client()
        movie_html = '<a href="' + MOVIE + '">Test</a>'
        series_html = '<a href="' + SHOW + '">Test series</a>'
        with patch.object(client, 'fetch', side_effect=[(movie_html, bombuj.FILMS), (series_html, bombuj.SERIES)]) as fetch:
            items = client.search('Test')
        self.assertEqual([item['kind'] for item in items], ['movie', 'tvshow'])
        self.assertTrue(all(call.kwargs['data'] == {'queryString': 'Test'} for call in fetch.call_args_list))

    def test_http_403_is_explained_without_retry_or_bypass(self):
        client = bombuj.Client()
        with patch.object(client.opener, 'open', side_effect=HTTPError(MOVIE, 403, 'Forbidden', {}, None)) as fetch:
            with self.assertRaisesRegex(bombuj.BombujError, 'přístup odmítl'):
                client.fetch(MOVIE)
        self.assertEqual(fetch.call_count, 1)

    def test_unicode_urls_and_timeout_are_sent_correctly(self):
        client = bombuj.Client(timeout=17)
        response = MagicMock()
        response.read.return_value = b'<html></html>'
        response.headers.get_content_charset.return_value = 'utf-8'
        response.geturl.return_value = MOVIE
        with patch.object(client.opener, 'open') as fetch:
            fetch.return_value.__enter__.return_value = response
            client.fetch(bombuj.FILMS + '/zanre/?zaner=Akční')
        self.assertIn('Ak%C4%8Dn%C3%AD', fetch.call_args.args[0].full_url)
        self.assertEqual(fetch.call_args.kwargs['timeout'], 17)


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.media_headers.return_value = {'Referer': MOVIE, 'User-Agent': 'test'}

    def test_normal_wrapper_chain_reaches_resolveurl_with_referer(self):
        second = bombuj.FILMS + '/prehravace_final/streamtape.com7.php?code=encoded'
        pages = {WRAPPER: ('<script>$(x).html(\'<iframe src="' + second + '"></iframe>\')</script>', WRAPPER),
                 second: ('<iframe src="' + EMBED + '"></iframe>', second)}
        self.client.fetch.side_effect = lambda url, **kwargs: pages[url]
        hosted = MagicMock()
        hosted.resolve.return_value = {'url': VIDEO + '|Referer=https%3A%2F%2Fstreamtape.com%2F', 'subs': {'cs': 'https://cdn.example/sub.vtt'}}
        factory = MagicMock(return_value=hosted)
        result = Resolver(self.client, factory).resolve(WRAPPER, MOVIE)
        factory.assert_called_once_with(EMBED + '$$' + second, subs=True)
        self.assertEqual(result['subtitles'], ['https://cdn.example/sub.vtt'])
        self.assertIn('|Referer=', result['url'])

    def test_direct_source_preserves_auth_header_and_uses_no_hosted_resolver(self):
        factory = MagicMock()
        result = Resolver(self.client, factory).resolve(VIDEO + '|Referer=custom&Cookie=session')
        headers = parse_qs(result['url'].split('|')[1])
        self.assertEqual(headers['Referer'], ['custom'])
        self.assertEqual(headers['Cookie'], ['session'])
        factory.assert_not_called()

    def test_html5_hls_and_subtitle_sources(self):
        self.client.fetch.return_value = ('<video><source src="//cdn.example/x.m3u8?sig=1&amp;x=2"><track kind="subtitles" src="/sub.vtt"></video>', WRAPPER)
        result = Resolver(self.client).resolve(WRAPPER)
        self.assertTrue(result['url'].startswith('https://cdn.example/x.m3u8?sig=1&x=2|'))
        self.assertEqual(result['subtitles'], [bombuj.FILMS + '/sub.vtt'])

    def test_cancel_quality_selection_does_not_play(self):
        self.client.fetch.return_value = ("file:'https://cdn.example/a.mp4'; file:'https://cdn.example/b.mp4'", WRAPPER)
        self.assertIsNone(Resolver(self.client, choose=lambda _: -1).resolve(WRAPPER))

    def test_cycles_and_unsupported_hosts_fail_cleanly(self):
        self.client.fetch.return_value = ('<iframe src="' + WRAPPER + '"></iframe>', WRAPPER)
        with self.assertRaisesRegex(bombuj.BombujError, 'smyčku'):
            Resolver(self.client).resolve(WRAPPER)
        self.client.fetch.return_value = ('<html>no media</html>', EMBED)
        with self.assertRaisesRegex(bombuj.BombujError, 'ResolveURL'):
            Resolver(self.client).resolve(EMBED)

    def test_provider_exception_does_not_expose_tokens(self):
        hosted = MagicMock()
        hosted.resolve.side_effect = RuntimeError('private-token-value')
        with self.assertRaises(bombuj.BombujError) as caught:
            Resolver(self.client, MagicMock(return_value=hosted)).resolve(EMBED)
        self.assertNotIn('private-token-value', str(caught.exception))

    def test_comment_frames_and_challenge_frames_are_ignored(self):
        text = '<iframe src="https://google.com/recaptcha"></iframe><iframe src="/comments/index.php"></iframe><iframe src="' + EMBED + '"></iframe>'
        self.assertEqual(embed_sources(text, WRAPPER), [EMBED])


class FavouriteTests(unittest.TestCase):
    def test_favourites_survive_restart_and_remove(self):
        with tempfile.TemporaryDirectory() as profile:
            favourites = Favourites(profile)
            entry = {'url': MOVIE, 'title': 'Žluťoučký test', 'kind': 'movie'}
            favourites.add(entry)
            favourites.add(entry)
            self.assertEqual(Favourites(profile).all(), [entry])
            favourites.remove(MOVIE)
            self.assertEqual(Favourites(profile).all(), [])
            self.assertFalse(Path(profile, 'favourites.json.tmp').exists())


class KodiFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}
        with patch.dict(sys.modules, cls.kodi):
            spec = importlib.util.spec_from_file_location('bombuj_main_test', ROOT / 'main.py')
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)

    def setUp(self):
        for mock in self.kodi.values():
            mock.reset_mock(return_value=True, side_effect=True)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kodi['xbmcvfs'].translatePath.return_value = self.temp.name
        self.addon = self.kodi['xbmcaddon'].Addon.return_value
        self.addon.getAddonInfo.side_effect = lambda key: self.temp.name if key == 'profile' else str(ROOT)
        self.addon.getSetting.return_value = 'false'
        self.client = bombuj.Client()
        self.app = self.module.App('plugin://plugin.video.bombuj/', 7, self.addon, self.client)
        self.player = self.kodi['xbmcplugin']
        self.item = self.kodi['xbmcgui'].ListItem.return_value

    def last_query(self):
        return urlsplit(self.player.addDirectoryItem.call_args.args[1]).query

    def test_movies_menu_has_valid_listing_routes(self):
        self.app.run('action=movies')
        self.assertEqual(self.player.addDirectoryItem.call_count, 7)
        for call in self.player.addDirectoryItem.call_args_list[:5]:
            query = parse_qs(urlsplit(call.args[1]).query)
            self.assertEqual(query['action'], ['listing'])
            self.assertIn('page=1', query['url'][0])

    def test_movie_to_sources_to_playback(self):
        with patch.object(self.client, 'fetch', return_value=(CATALOGUE, bombuj.FILM_LIST)):
            self.app.run('action=listing&url=' + bombuj.FILM_LIST.replace('&', '%26') + '&kind=movie')
        source_query = urlsplit(self.player.addDirectoryItem.call_args_list[0].args[1]).query
        with patch.object(self.client, 'fetch', return_value=(DETAIL + SOURCES, MOVIE)), \
                patch.object(self.app, '_supports_host', return_value=True):
            self.app.run(source_query)
        play_query = self.last_query()
        with patch.object(self.app, '_hosted_factory', return_value=None), \
                patch.object(self.client, 'fetch', return_value=('<video src="' + VIDEO + '"></video>', WRAPPER)):
            self.app.run(play_query)
        self.player.setResolvedUrl.assert_called_once_with(7, True, self.item)
        self.item.setPath.assert_called_once()
        self.assertTrue(self.item.setPath.call_args.args[0].startswith(VIDEO + '|'))

    def test_series_to_season_to_episode(self):
        season_html = '<a href="' + SEASON.replace('&', '&amp;') + '">Série 2</a>'
        with patch.object(self.client, 'fetch', return_value=(season_html, SHOW)):
            self.app.run('action=seasons&url=' + SHOW)
        season_query = self.last_query()
        with patch.object(self.client, 'fetch', return_value=('<a href="' + EPISODE + '">3. Časť</a>', SEASON)):
            self.app.run(season_query)
        self.assertEqual(parse_qs(self.last_query())['action'], ['sources'])
        self.assertEqual(parse_qs(self.last_query())['url'], [EPISODE])

    def test_search_cancellation_does_not_request_network(self):
        self.kodi['xbmcgui'].Dialog.return_value.input.return_value = ''
        with patch.object(self.client, 'fetch') as fetch:
            self.app.run('action=search')
        fetch.assert_not_called()
        self.player.endOfDirectory.assert_called_once_with(7, succeeded=False, cacheToDisc=False)

    def test_failed_playback_always_calls_failed_resolution(self):
        with patch.object(self.app, '_hosted_factory', return_value=None), \
                patch.object(self.client, 'fetch', side_effect=bombuj.BombujError('unavailable')):
            self.app.run('action=play&url=' + WRAPPER.replace('&', '%26'))
        self.player.setResolvedUrl.assert_called_once_with(7, False, self.item)

    def test_manifest_and_settings_parse(self):
        root = ET.parse(ROOT / 'addon.xml').getroot()
        self.assertEqual(root.get('id'), 'plugin.video.bombuj')
        dependency = next(item for item in root.find('requires') if item.get('addon') == 'script.module.resolveurl')
        self.assertEqual(dependency.get('version'), '5.1.213')
        self.assertIsNone(dependency.get('optional'))
        ET.parse(ROOT / 'resources/settings.xml')


if __name__ == '__main__':
    unittest.main()
