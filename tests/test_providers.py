"""Portable player API clients; no real tokens, provider code execution or media."""
import base64
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib.bombuj import BombujError
from resources.lib.playback import Resolver
from resources.lib import providers, va_codec

PAGE = 'https://player.example/embed/tv/tt123/2/6'
WRAPPER = 'https://serialy.bombuj.si/serial/s2/player.php'
STREAM = 'https://cdn.example/stream-one'
SUB = 'https://subs.example/czech.vtt'
MASTER = '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000000\nvariant.m3u8\n'
VARIANT = '#EXTM3U\n#EXTINF:10,\npart.ts\n#EXT-X-ENDLIST\n'
# Ciphertext produced independently using Node/OpenSSL chacha20, counter 0.
ENVELOPE = ('AAECAwQFBgcICQoLeE6FYbKxe7JaQOGeGBij9+W9vqer5oXRzh23MLoflCOh'
            'i+oWt/oDE++BMWoaSlo3aGqMJmdy1JP+OH7/DQ==')


def leb(value):
    result = bytearray()
    while True:
        byte = value & 127
        value >>= 7
        result.append(byte | (128 if value else 0))
        if not value:
            return bytes(result)


def module_fixture(offset=2048):
    # Synthetic public data shares. No provider's real key or module is stored.
    key = bytes(range(32))
    mask = bytes([0xa5] * 32)
    data = b'\x02\x00\x41\x00\x0b\x20' + mask
    data += b'\x00\x41' + leb(offset) + b'\x0b\x20' + bytes(a ^ b for a, b in zip(key, mask))
    return b'\x00asm\x01\x00\x00\x00\x0b' + leb(len(data)) + data


def response(value, url):
    return (json.dumps(value).encode('utf-8') if not isinstance(value, bytes) else value), url, {}


def config_page(**changes):
    config = {'streamDataApiUrl': 'https://streamdata.vaplayer.ru/api.php', 'mediaType': 'tv',
              'mediaId': 'tt123', 'idType': 'imdb', 'season': 2, 'episode': 6,
              'apiToken': 'server-issued-grant', 'rateLimited': False,
              'externalSub': {'file': SUB, 'label': 'Czech', 'lang': 'cs'}}
    config.update(changes)
    return '<script>var CONFIG=' + json.dumps(config) + ';</script>'


class EnvelopeTests(unittest.TestCase):
    def test_chacha20_rfc8439_block_vector(self):
        # RFC 8439 section 2.3.2, independent published test vector.
        expected = bytes.fromhex('10f1e7e4d13b5915500fdd1fa32071c4'
                                 'c7d1f4c733c068030422aa9ac3d46c4e'
                                 'd2826446079faa0914c2d705d98b02a2'
                                 'b5129cd1de164eb9cbd083e8a2503c4e')
        result = va_codec.chacha20(bytes(64), bytes(range(32)),
                                   bytes.fromhex('000000090000004a00000000'), counter=1)
        self.assertEqual(result, expected)

    def test_rotating_public_tables_and_openssl_ciphertext(self):
        for offset in (2048, 3072):
            with self.subTest(offset=offset):
                self.assertEqual(va_codec.decode_streams(ENVELOPE, module_fixture(offset)),
                                 [STREAM, 'https://cdn.example/stream-two'])

    def test_untrusted_code_sections_are_never_executed(self):
        module = module_fixture() + b'\x0a\x07invalid'
        self.assertEqual(va_codec.decode_streams(ENVELOPE, module)[0], STREAM)

    def test_invalid_envelopes_and_module_limits(self):
        for module in (b'bad', b'\x00asm\x01\x00\x00\x00', module_fixture()[:-1],
                       module_fixture() + b'\x08\x01\x00', b'x' * 65537):
            with self.subTest(module_length=len(module)), self.assertRaises((ValueError, IndexError)):
                va_codec.decode_streams(ENVELOPE, module)
        for encoded in ('%%%invalid', '', base64.b64encode(b'short').decode(), 'A' * 90001):
            with self.subTest(encoded_length=len(encoded)), self.assertRaises(ValueError):
                va_codec.decode_streams(encoded, module_fixture())


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()

    def test_known_declared_iframe_api_returns_player_url(self):
        for base, endpoint in (('https://vidsrc.sh/embed/tv?imdb=tt123', '/vs_src.php?type=tv&id=tt123'),
                               ('https://vaplayer.ru/embed/tv/tt123/2/6', '/embed/va_src.php?path=tv')):
            with self.subTest(base=base):
                api = 'https://' + urlsplit(base).netloc + endpoint
                self.client.fetch_resource.return_value = response({'src': PAGE}, api)
                self.assertEqual(providers.wrapper_sources(self.client, '<iframe data-api="' + endpoint + '">', base), [PAGE])
                call = self.client.fetch_resource.call_args
                self.assertEqual(call.kwargs['referer'], base)
                self.assertEqual(call.kwargs['timeout'], 8)

    def test_unknown_cross_origin_and_mutating_routes_not_requested(self):
        cases = [('https://other.example/', '/vs_src.php'),
                 ('https://vidsrc.sh/', 'https://other.example/vs_src.php'),
                 ('https://vidsrc.sh/', '/logout'), ('https://vidsrc.sh/', 'http://[bad')]
        for base, endpoint in cases:
            self.assertEqual(providers.wrapper_sources(self.client, '<iframe data-api="' + endpoint + '">', base), [])
        self.client.fetch_resource.assert_not_called()

    def test_api_failure_or_unsafe_source_does_not_expose_provider_text(self):
        api = 'https://vidsrc.sh/vs_src.php'
        for payload in ({'src': 'javascript:alert(1)'}, {'src': 'data:text/html,secret'}, {'error': 'private-token'}, []):
            self.client.fetch_resource.return_value = response(payload, api)
            with self.assertRaises(BombujError) as caught:
                providers.wrapper_sources(self.client, '<iframe data-api="/vs_src.php">', 'https://vidsrc.sh/')
            self.assertNotIn('private-token', str(caught.exception))
        self.client.fetch_resource.side_effect = TimeoutError('signed-secret-url')
        with self.assertRaises(BombujError) as caught:
            providers.wrapper_sources(self.client, '<iframe data-api="/vs_src.php">', 'https://vidsrc.sh/')
        self.assertNotIn('signed-secret-url', str(caught.exception))

    def test_duplicate_declared_api_not_requested_twice(self):
        api = 'https://vidsrc.sh/vs_src.php'
        self.client.fetch_resource.return_value = response({'src': PAGE}, api)
        markup = '<iframe data-api="/vs_src.php"></iframe>' * 2
        self.assertEqual(providers.wrapper_sources(self.client, markup, 'https://vidsrc.sh/'), [PAGE])
        self.client.fetch_resource.assert_called_once()

    def test_landing_json_uses_same_origin_player_without_executing_js(self):
        text = '<script>var CFG=window.CFG||{}; window.CFG=' + json.dumps({
            'metaApi': 'https://data.vidsrc.sh/api.php?imdb=tt123',
            'playerUrl': '/embed/player/tv/tt123/2/6?vs=issued'}) + ';</script>'
        self.assertEqual(providers.wrapper_sources(self.client, text, PAGE),
                         ['https://player.example/embed/player/tv/tt123/2/6?vs=issued'])
        self.client.fetch_resource.assert_not_called()

    def test_challenge_detection_ignores_scripts_and_comments(self):
        self.assertFalse(providers.browser_challenge('<script>/* captcha and verify human */</script><div>Player</div>'))
        self.assertFalse(providers.browser_challenge('<!-- checking your browser --><video></video>'))
        for text in ('<div class="cf-turnstile"></div>', '<form id="challenge-form"></form>',
                     '<h1>Verify you are human</h1>'):
            self.assertTrue(providers.browser_challenge(text))


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.media_headers.return_value = {'User-Agent': 'test', 'Referer': PAGE}
        self.payload = {'status_code': '200', 'data': {'stream_urls': ENVELOPE},
                        'va': {'wasm_url': 'https://streamdata.vaplayer.ru/codec.wasm'},
                        'default_subs': [{'url': 'https://subs.example/en.vtt', 'lang': 'English', 'code': 'eng'}]}
        self.client.fetch_resource.side_effect = self.fetch

    def fetch(self, url, **kwargs):
        path = urlsplit(url).path
        if path == '/api.php':
            return response(self.payload, url)
        if path == '/codec.wasm':
            return module_fixture(), url, {}
        if path == '/generate.php':
            return b'host-issued-token', url, {}
        if path == '/stream-one':
            return MASTER.encode(), url, {}
        if path == '/variant.m3u8':
            return VARIANT.encode(), url, {}
        raise AssertionError('unexpected request')

    def test_vidapi_grants_decoded_streams_headers_and_subtitles(self):
        result = providers.api_player(self.client, config_page(), PAGE)
        self.assertEqual(result['url'], STREAM + '?token=host-issued-token')
        self.assertEqual(result['mimetype'], 'application/vnd.apple.mpegurl')
        self.assertTrue(result['inputstream'])
        self.assertEqual(result['manifest_params'], 'token=host-issued-token')
        self.assertEqual(result['stream_params'], result['manifest_params'])
        self.assertEqual(result['http_headers']['Origin'], 'https://player.example')
        self.assertEqual([item['language'] for item in result['subtitle_tracks']], ['cs', 'en'])
        first = self.client.fetch_resource.call_args_list[0]
        query = parse_qs(urlsplit(first.args[0]).query)
        self.assertEqual(query['api_token'], ['server-issued-grant'])
        self.assertEqual(query['episode'], ['6'])
        self.assertEqual(self.client.fetch_resource.call_count, 5)

    def test_vidsrc_config_and_envelope(self):
        self.payload['vs'] = self.payload.pop('va')
        self.payload['vs']['wasm_url'] = 'https://data.vidsrc.sh/codec.wasm'
        page = config_page(streamDataApiUrl=None, metaApi='https://data.vidsrc.sh/api.php?type=tv',
                           externalSub=None, subUrl=SUB)
        result = providers.api_player(self.client, page, PAGE)
        self.assertTrue(result['url'].startswith(STREAM))
        self.assertEqual(result['subtitle_tracks'][0]['url'], SUB)

    def test_plain_stream_list_and_movie_identity(self):
        self.payload['data']['stream_urls'] = [STREAM]
        result = providers.api_player(self.client, config_page(mediaType='movie', mediaId=123, idType='tmdb'), PAGE)
        query = parse_qs(urlsplit(self.client.fetch_resource.call_args_list[0].args[0]).query)
        self.assertEqual(query['tmdb'], ['123'])
        self.assertNotIn('season', query)
        self.assertTrue(result['url'].startswith(STREAM))
        self.assertFalse(any('/codec.wasm' in call.args[0] for call in self.client.fetch_resource.call_args_list))

    def test_host_token_preserves_encoded_signed_query_and_repeated_parameters(self):
        signed = STREAM + '?sig=a%2fb+raw&x=1&x=2&token=old'
        result = providers._with_token(signed, 'new+/=')
        self.assertTrue(result.startswith(STREAM + '?sig=a%2fb+raw&x=1&x=2&'))
        self.assertEqual(parse_qs(urlsplit(result).query)['token'], ['new+/='])
        self.assertNotIn('token=old', result)

    def test_no_grant_or_rate_limit_never_mints_or_retries(self):
        for changes in ({'apiToken': ''}, {'rateLimited': True}, {'episode': True}):
            with self.subTest(changes=changes), self.assertRaises(BombujError):
                providers.api_player(self.client, config_page(**changes), PAGE)
        self.client.fetch_resource.assert_not_called()

    def test_denied_response_stops_without_retry_or_forged_token(self):
        self.client.fetch_resource.side_effect = HTTPError('https://api.example/?secret', 403, 'secret', {}, None)
        with self.assertRaises(BombujError) as caught:
            providers.api_player(self.client, config_page(), PAGE)
        self.client.fetch_resource.assert_called_once()
        self.assertNotIn('secret', str(caught.exception))

    def test_unrelated_config_does_not_trigger_network(self):
        for page in ('<video></video>', config_page(streamDataApiUrl='https://other.example/api.php'),
                     config_page(streamDataApiUrl='http://[bad')):
            self.assertIsNone(providers.api_player(self.client, page, PAGE))
        self.client.fetch_resource.assert_not_called()

    def test_unknown_envelope_and_invalid_streams_fail_cleanly(self):
        for stream in ('%%%private-token', [], ['javascript:alert(1)'], ['https://cdn.example/x|Cookie=secret']):
            self.payload['data']['stream_urls'] = stream
            with self.subTest(stream_type=type(stream).__name__), self.assertRaises(BombujError) as caught:
                providers.api_player(self.client, config_page(), PAGE)
            self.assertNotIn('private-token', str(caught.exception))
            self.assertNotIn('Cookie=', str(caught.exception))

    def test_cross_origin_manifest_rejected_before_token_is_forwarded(self):
        def fetch(url, **kwargs):
            if urlsplit(url).path == '/stream-one':
                return b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nhttps://foreign.example/v.m3u8\n', url, {}
            return self.fetch(url, **kwargs)
        self.client.fetch_resource.side_effect = fetch
        with self.assertRaises(BombujError):
            providers.api_player(self.client, config_page(), PAGE)
        self.assertFalse(any(urlsplit(call.args[0]).hostname == 'foreign.example'
                             for call in self.client.fetch_resource.call_args_list))

    def test_bad_subtitle_metadata_does_not_block_stream(self):
        self.payload['default_subs'] = 123
        result = providers.api_player(self.client, config_page(), PAGE)
        self.assertTrue(result['url'].startswith(STREAM))
        self.assertEqual(result['subtitle_tracks'][0]['url'], SUB)

    def test_external_caption_precedes_stale_other_language_index(self):
        page = config_page(externalSub=None, subUrl=SUB)
        self.payload['default_subs'] = [
            {'url': 'https://subs.example/cs-missing', 'lang': 'Czech', 'code': 'cze'},
            {'url': 'https://subs.example/sk-missing', 'lang': 'Slovak', 'code': 'slk'},
            {'url': 'https://subs.example/en', 'lang': 'English', 'code': 'eng'}]
        result = providers.api_player(self.client, page, PAGE)
        self.assertEqual([item['language'] for item in result['subtitle_tracks']], ['cs', 'sk', '', 'en'])
        self.assertEqual(result['subtitle_tracks'][2]['url'], SUB)

    def test_full_vidsrc_wrapper_chain_uses_fallback_when_resolver_has_no_plugin(self):
        landing = '<script>window.CFG=' + json.dumps({'metaApi': 'https://data.vidsrc.sh/api.php',
                  'playerUrl': '/embed/player/tv/tt123/2/6'}) + ';</script>'
        pages = {WRAPPER: '<iframe src="https://vidsrc.sh/embed/tv?imdb=tt123">',
                 'https://vidsrc.sh/embed/tv?imdb=tt123': '<iframe data-api="/vs_src.php">',
                 'https://player.example/landing': landing,
                 'https://player.example/embed/player/tv/tt123/2/6': config_page()}
        self.client.fetch.side_effect = lambda url, **kw: (pages[url], url)
        def fetch(url, **kw):
            if urlsplit(url).path == '/vs_src.php':
                return response({'src': 'https://player.example/landing'}, url)
            return self.fetch(url, **kw)
        self.client.fetch_resource.side_effect = fetch
        factory = MagicMock(return_value=None)
        result = Resolver(self.client, factory).resolve(WRAPPER)
        self.assertEqual(result['url'], STREAM + '?token=host-issued-token')
        self.assertEqual(self.client.fetch.call_count, 4)

    def test_netu_disabled_wrapper_and_vidlink_have_specific_messages(self):
        self.client.fetch.return_value = ('<div>Prehrávač je nefunkčný, použite iný prehrávač.</div>', WRAPPER)
        with self.assertRaisesRegex(BombujError, 'nefunkční'):
            Resolver(self.client, lambda *a, **k: None).resolve(WRAPPER)
        self.client.fetch.return_value = ('<div>Fetching Data, Please wait...</div>', 'https://vidlink.pro/tv/1/2/6')
        with self.assertRaisesRegex(BombujError, 'podepisování'):
            Resolver(self.client, lambda *a, **k: None).resolve('https://vidlink.pro/tv/1/2/6')


class KodiProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}
        with patch.dict(sys.modules, cls.kodi):
            spec = importlib.util.spec_from_file_location('provider_main_test', ROOT / 'main.py')
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)

    def test_extensionless_hls_gets_isa_params_and_headers(self):
        for mock in self.kodi.values():
            mock.reset_mock(return_value=True, side_effect=True)
        with tempfile.TemporaryDirectory() as profile:
            self.kodi['xbmcvfs'].translatePath.return_value = profile
            addon = self.kodi['xbmcaddon'].Addon.return_value
            addon.getAddonInfo.return_value = profile
            addon.getSetting.return_value = 'false'
            app = self.module.App('plugin://plugin.video.bombuj/', 7, addon)
            result = {'url': STREAM + '?token=issued', 'mimetype': 'application/vnd.apple.mpegurl',
                      'inputstream': True, 'http_headers': {'User-Agent': 'test', 'Referer': PAGE},
                      'manifest_params': 'token=issued', 'stream_params': 'token=issued'}
            with patch.object(self.module.Resolver, 'resolve', return_value=result), \
                    patch.object(self.module.SubtitleCache, 'prepare', return_value=[]):
                app.play(PAGE)
            item = self.kodi['xbmcgui'].ListItem.return_value
            item.setPath.assert_called_once_with(result['url'])
            item.setMimeType.assert_called_once_with('application/vnd.apple.mpegurl')
            item.setProperty.assert_any_call('inputstream', 'inputstream.adaptive')
            item.setProperty.assert_any_call('inputstream.adaptive.manifest_params', 'token=issued')
            item.setProperty.assert_any_call('inputstream.adaptive.stream_params', 'token=issued')
            header_calls = [call for call in item.setProperty.call_args_list if call.args[0].endswith('_headers')]
            self.assertEqual(len(header_calls), 2)
            self.assertTrue(all(parse_qs(call.args[1])['Referer'] == [PAGE] for call in header_calls))
            self.kodi['xbmcplugin'].setResolvedUrl.assert_called_once_with(7, True, item)

    def test_kodi22_omits_removed_manifest_type_property(self):
        for version in ('22.0-RC2', '21.90.902'):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as profile:
                for mock in self.kodi.values():
                    mock.reset_mock(return_value=True, side_effect=True)
                self.kodi['xbmc'].getInfoLabel.return_value = version
                self.kodi['xbmcvfs'].translatePath.return_value = profile
                addon = self.kodi['xbmcaddon'].Addon.return_value
                addon.getAddonInfo.return_value = profile
                result = {'url': STREAM, 'mimetype': 'application/vnd.apple.mpegurl',
                          'inputstream': True, 'http_headers': {'Referer': PAGE},
                          'manifest_params': 'token=issued', 'stream_params': 'token=issued'}
                app = self.module.App('plugin://plugin.video.bombuj/', 7, addon)
                with patch.object(self.module.Resolver, 'resolve', return_value=result), \
                        patch.object(self.module.SubtitleCache, 'prepare', return_value=[]):
                    app.play(PAGE)
                item = self.kodi['xbmcgui'].ListItem.return_value
                self.assertFalse(any(call.args[0] == 'inputstream.adaptive.manifest_type'
                                     for call in item.setProperty.call_args_list))
                item.setProperty.assert_any_call('inputstream.adaptive.stream_params', 'token=issued')


class LivePlayerCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('provider_live_test', ROOT / 'tools/check_live.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_probe_reports_supported_and_unavailable_sources_without_urls(self):
        import io
        client = MagicMock()
        client.sources.return_value = ([{'title': name, 'url': 'https://example.test/' + name, 'vip': False}
                                        for name in ('Netu.tv', 'VidSrc', 'VidLink', 'Vidapi')], {})
        result = {'manifest_response': (MASTER.encode(), STREAM, {}), 'subtitle_tracks': [{}, {}]}
        with patch.object(self.module.Resolver, 'resolve', side_effect=[BombujError('Source unavailable'), result,
                           BombujError('Signing unsupported'), result]), patch('sys.stdout', io.StringIO()) as output:
            reports = self.module.check_players(client, 'https://serialy.bombuj.si/serial/test-2x6')
        self.assertEqual([report['hls'] for report in reports], [False, True, False, True])
        self.assertNotIn('https://', output.getvalue())
        client.fetch_resource.assert_not_called()


if __name__ == '__main__':
    unittest.main()
