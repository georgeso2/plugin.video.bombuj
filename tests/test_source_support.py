"""Menu filtering distinguishes native handlers, resolver support and dependencies."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib.source_support import SourceFilter, player_host

BASE = 'https://serialy.bombuj.si/serial/test-2x6'
WRAPPER = 'https://serialy.bombuj.si/serial/source/'


def source(name, wrapper='player.php', **changes):
    result = {'title': name, 'url': WRAPPER + wrapper + '?id=1&vh=netu.tv',
              'language': 'Česky/slovenské titulky', 'vip': False}
    result.update(changes)
    return result


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.support = MagicMock(return_value=False)
        self.filter = SourceFilter(self.client, self.support, True, BASE)

    def test_wrapper_precedes_misleading_netu_query(self):
        for wrapper, host in (('vidsrc.php', 'vidsrc.sh'), ('vidstream.php', 'vaplayer.ru')):
            item = source('Player', wrapper)
            self.assertEqual(player_host(item), (host, True))
            self.assertEqual(self.filter.reason(item), '')
        self.support.assert_not_called()
        self.client.fetch_resource.assert_not_called()

    def test_local_handlers_require_enabled_inputstream(self):
        self.filter.isa_available = False
        for item in (source('VidSrc', 'vidsrc.php'), source('Vidapi (new)', 'vidstream.php')):
            self.assertEqual(self.filter.reason(item), 'inputstream')
        self.support.assert_not_called()

    def test_native_media_does_not_require_resolveurl(self):
        self.filter.isa_available = False
        for url in ('https://cdn.example/movie.mp4', 'https://cdn.example/live.m3u8?sig=1'):
            self.assertEqual(self.filter.reason(source('Video', url=url)), '')
        self.assertEqual(self.filter.reason(source('Video', url='https://cdn.example/live.mpd')), 'inputstream')
        self.support.assert_not_called()

    def test_missing_resolvers_are_hidden_and_future_resolver_is_allowed(self):
        for name, wrapper in (('VidLink', 'vidlink.php'), ('Videasy', 'videasy.php'),
                              ('Vidnest', 'vidnest.php'), ('Primewire', 'primewire.php')):
            self.assertEqual(self.filter.reason(source(name, wrapper)), 'unsupported')
        future = SourceFilter(self.client, lambda domain: domain == 'vidlink.pro', True, BASE)
        self.assertEqual(future.reason(source('VidLink', 'vidlink.php')), '')

    def test_same_brand_on_a_different_domain_does_not_prove_support(self):
        filters = SourceFilter(self.client, lambda host: host in ('vidnest.io', 'vidnest.live'), True, BASE)
        self.assertEqual(player_host(source('Vidnest (new)', 'vidnest.php')), ('vidnest.fun', False))
        self.assertEqual(filters.reason(source('Vidnest (new)', 'vidnest.php')), 'unsupported')
        self.assertEqual(filters.reason(source('Vidnest.io', url='https://vidnest.io/e/video')), '')

    def test_resolver_availability_cached_per_host(self):
        self.support.return_value = True
        self.assertEqual(self.filter.reason(source('Byse.sx')), '')
        self.assertEqual(self.filter.reason(source('Byse.sx', url=WRAPPER + 'player.php?id=2')), '')
        self.support.assert_called_once_with('byse.sx')
        self.client.fetch_resource.assert_not_called()

    def test_unknown_wrapper_or_broken_capability_lookup_not_falsely_hidden(self):
        self.assertEqual(self.filter.reason(source('HTML5', url=WRAPPER + 'generic.php')), '')
        self.support.side_effect = RuntimeError('private-token')
        self.assertEqual(self.filter.reason(source('Other.example')), '')

    def test_netu_explicitly_disabled_page_is_hidden_without_resolving_video(self):
        self.support.return_value = True
        first = WRAPPER + 'player.php?id=1&vh=netu.tv'
        second = WRAPPER + 'netu.tv7.php?code=private'
        self.client.fetch_resource.side_effect = [
            (('<iframe src="' + second + '"></iframe>').encode(), first, {}),
            ('<div>Prehrávač je nefunkčný, použite iný prehrávač.</div>'.encode(), second, {})]
        item = source('Netu.tv')
        self.assertEqual(self.filter.reason(item), 'unavailable')
        self.assertEqual(self.filter.reason(item), 'unavailable')
        self.assertEqual(self.client.fetch_resource.call_count, 2)
        self.client.fetch.assert_not_called()
        self.client.resolve.assert_not_called()
        self.assertTrue(all(call.kwargs['timeout'] == 5 for call in self.client.fetch_resource.call_args_list))

    def test_netu_external_embed_not_fetched_during_menu(self):
        self.support.return_value = True
        self.client.fetch_resource.return_value = (b'<iframe src="https://netu.tv/e/video"></iframe>',
                                                   WRAPPER + 'player.php', {})
        self.assertEqual(self.filter.reason(source('Netu.tv')), '')
        self.client.fetch_resource.assert_called_once()

    def test_temporary_netu_http_failure_does_not_disable_supported_provider(self):
        self.support.return_value = True
        self.client.fetch_resource.side_effect = TimeoutError('signed-url')
        self.assertEqual(self.filter.reason(source('Netu.tv')), '')


class SourceMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}
        with patch.dict(sys.modules, cls.kodi):
            spec = importlib.util.spec_from_file_location('source_menu_main_test', ROOT / 'main.py')
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)

    def setUp(self):
        for mock in self.kodi.values():
            mock.reset_mock(return_value=True, side_effect=True)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kodi['xbmcvfs'].translatePath.return_value = self.temp.name
        self.kodi['xbmc'].getCondVisibility.return_value = True
        addon = self.kodi['xbmcaddon'].Addon.return_value
        addon.getAddonInfo.return_value = self.temp.name
        addon.getSetting.return_value = 'false'
        self.client = MagicMock()
        self.entries = [source('Byse.sx'), source('VidSrc', 'vidsrc.php'),
                        source('Vidapi (new)', 'vidstream.php'), source('VidLink', 'vidlink.php')]
        self.client.sources.return_value = (self.entries, {'title': 'Episode', 'image': '', 'kind': 'episode'})
        self.app = self.module.App('plugin://plugin.video.bombuj/', 7, addon, self.client)
        self.app._supports_host = lambda host: host == 'byse.sx'

    def test_only_supported_players_are_listed_without_resolving_them(self):
        with patch.object(self.app, '_hosted_factory', side_effect=AssertionError('must not resolve menu items')):
            self.app.sources(BASE)
        self.assertEqual(self.kodi['xbmcplugin'].addDirectoryItem.call_count, 3)
        labels = [call.kwargs['label'] for call in self.kodi['xbmcgui'].ListItem.call_args_list]
        self.assertTrue(any('VidSrc' in label for label in labels))
        self.assertFalse(any('VidLink' in label for label in labels))
        self.client.fetch_resource.assert_not_called()

    def test_missing_or_disabled_inputstream_keeps_byse_and_explains_filter(self):
        self.kodi['xbmc'].getCondVisibility.return_value = False
        self.app.sources(BASE)
        self.assertEqual(self.kodi['xbmcplugin'].addDirectoryItem.call_count, 1)
        notice = self.kodi['xbmcgui'].Dialog.return_value.notification.call_args.args[1]
        self.assertIn('InputStream Adaptive', notice)
        self.kodi['xbmc'].getCondVisibility.assert_called_once_with('System.AddonIsEnabled(inputstream.adaptive)')

    def test_empty_after_filter_shows_notice_and_successful_directory(self):
        self.client.sources.return_value = ([self.entries[-1]], {'title': 'Episode', 'image': ''})
        self.app.sources(BASE)
        self.kodi['xbmcplugin'].addDirectoryItem.assert_not_called()
        notice = self.kodi['xbmcgui'].Dialog.return_value.notification.call_args.args[1]
        self.assertIn('podporované přehrávače', notice)
        self.kodi['xbmcplugin'].endOfDirectory.assert_called_once_with(7, succeeded=True, cacheToDisc=False)

    def test_public_resolver_metadata_ignores_wildcards_and_queries_no_video(self):
        module = types.ModuleType('resolveurl')
        wildcard = types.SimpleNamespace(domains=['*'])
        byse = types.SimpleNamespace(domains=['byse.sx', 'filemoon.sx'])
        module.relevant_resolvers = MagicMock(return_value=[wildcard, byse])
        with patch.dict(sys.modules, {'resolveurl': module}):
            self.assertTrue(self.module.App._supports_host('byse.sx'))
            self.assertFalse(self.module.App._supports_host('vidlink.pro'))
        module.relevant_resolvers.assert_any_call('byse.sx', include_universal=False, include_external=True)


if __name__ == '__main__':
    unittest.main()
