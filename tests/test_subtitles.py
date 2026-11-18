"""Subtitle discovery, bounded transport, validation and playback regressions."""
from email.message import Message
from http.cookiejar import Cookie
import io
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, HTTPCookieProcessor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib.bombuj import Client, SafeRedirectHandler
from resources.lib.playback import Resolver
from resources.lib import subtitles


PAGE = 'https://player.example/embed/123'
WRAPPER = 'https://www.bombuj.si/prehravace_final/player.php?id=1'
VIDEO = 'https://cdn.example/movie.mp4?token=private'
SUB = 'https://cdn.example/cs.vtt'
SRT = '1\n00:00:01,500 --> 00:00:03,250\nŽluťoučký kůň\n'
VTT = 'WEBVTT\n\ncue-1\n00:01.500 --> 00:03.250 align:start\n<v Anna><c.yellow>Žluťoučký</c> &amp; kůň</v>\nDruhý řádek\n'


def headers(content_type='text/plain; charset=utf-8'):
    result = Message()
    result['Content-Type'] = content_type
    return result


def resource(text=SRT, url=SUB, content_type='text/plain; charset=utf-8'):
    return text.encode('utf-8'), url, headers(content_type)


class DiscoveryTests(unittest.TestCase):
    def test_byse_remote_caption_parameters_preserve_urls_and_language_order(self):
        czech = SUB + '?signature=a%2Fb&name=%C4%8Desky+test'
        embed = PAGE + '?' + urlencode({'c1_file': '//cdn.example/en.vtt', 'c1_label': 'English',
                                        'c2_file': czech, 'c2_label': 'Czech',
                                        'c3_file': '../sk.vtt', 'c3_label': 'Slovak',
                                        'directSRT': 'true'})
        tracks = subtitles.url_tracks(embed, WRAPPER)
        self.assertEqual([item['language'] for item in tracks], ['cs', 'sk', 'en'])
        self.assertEqual(tracks[0]['url'], czech)
        self.assertEqual(tracks[1]['url'], 'https://player.example/sk.vtt')
        self.assertEqual(tracks[2]['url'], 'https://cdn.example/en.vtt')
        self.assertTrue(all(item['referer'] == WRAPPER for item in tracks))

    def test_byse_silo_style_iframe_and_ambiguous_label(self):
        embed = PAGE + '?' + urlencode({'c1_file': SUB, 'c1_label': 'CZ-SKtitulky', 'directSRT': 'true'})
        markup = '<iframe src="' + embed.replace('&', '&amp;') + '"></iframe>'
        tracks = subtitles.discover(markup, WRAPPER)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['url'], SUB)
        self.assertEqual(tracks[0]['label'], 'CZ-SKtitulky')
        self.assertEqual(tracks[0]['language'], '')
        self.assertEqual(tracks[0]['referer'], WRAPPER)
        self.assertEqual(subtitles.discover('<html>Byse Frontend</html>', embed)[0]['url'], SUB)

    def test_caption_parameters_ignore_unsafe_urls_and_missing_files(self):
        embed = PAGE + '?' + urlencode({'c1_file': 'javascript:alert(1)', 'c1_label': 'Czech',
                                        'c2_file': 'data:text/vtt,WEBVTT', 'c3_label': 'English',
                                        'c4_file': '/valid.vtt'})
        tracks = subtitles.url_tracks(embed)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['url'], 'https://player.example/valid.vtt')
        self.assertEqual(tracks[0]['language'], '')

    def test_html_tracks_relative_protocol_relative_and_metadata(self):
        tracks = subtitles.discover('''<track src="//cdn.example/en.vtt" srclang="en">
          <track kind="subtitles" data-src="../cz.srt?a=1&amp;b=2" srclang="cz" label="Czech">
          <track kind="captions" src="/sk.vtt" srclang="slk">
          <track kind="chapters" src="/chapters.vtt"><track src="/unknown.vtt">''', PAGE)
        self.assertEqual([item['language'] for item in tracks], ['cs', 'sk', 'en', ''])
        self.assertEqual(tracks[0]['url'], 'https://player.example/cz.srt?a=1&b=2')
        self.assertEqual(tracks[2]['url'], 'https://cdn.example/en.vtt')
        self.assertTrue(all(item['referer'] == PAGE for item in tracks))

    def test_jwplayer_js_objects_comments_and_escaped_urls(self):
        tracks = subtitles.discover(r'''<script>jwplayer('v').setup({playlist: [{
          file: 'video.mp4', tracks: [/* captions */ {file:'\/cz\u002evtt?x=1\x26y=2',
          kind:'captions', label:'Czech'}, {file:'//cdn.example/sk.srt', language:'sk'}]
        }]});</script>''', PAGE)
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]['language'], 'cs')
        self.assertEqual(tracks[0]['url'], 'https://player.example/cz.vtt?x=1&y=2')
        self.assertEqual(tracks[1]['language'], 'sk')

    def test_videojs_and_extensionless_caption_endpoints(self):
        tracks = subtitles.discover('''<script>videojs('v', {textTracks: [
          {kind:'subtitles', src:'/api/captions?id=1', srclang:'ces'},
          {kind:'captions', src:'/en.vtt', language:'eng'}]});
          player.addRemoteTextTrack({kind:'subtitles',src:'/sk',srclang:'sk'});</script>''', PAGE)
        self.assertEqual([item['language'] for item in tracks], ['cs', 'sk', 'en'])
        self.assertTrue(tracks[0]['url'].endswith('/api/captions?id=1'))

    def test_embedded_json_language_mapping_and_direct_urls(self):
        tracks = subtitles.discover('''<script type="application/json">{"config": {
          "subtitles": {"en":"/en.srt", "cz":"/cs.vtt", "slk":"/sk.srt"}}}</script>
          <script>const subtitleUrl = '/anonymous.ass';</script>''', PAGE)
        self.assertEqual([item['language'] for item in tracks], ['cs', 'sk', 'en', ''])
        self.assertEqual(len({item['url'] for item in tracks}), 4)

    def test_unknown_language_stays_unknown_and_no_script_is_executed(self):
        text = """<script>{captions: [{src:'/unknown',label:'Original subtitles'}]};
          eval('dangerous()'); {subtitles: [{src:'/another.vtt'}]};</script>"""
        self.assertEqual([item['language'] for item in subtitles.discover(text, PAGE)], ['', ''])
        self.assertEqual(subtitles.discover('<track src="/cc.vtt" label="CC">', PAGE)[0]['language'], '')

    def test_data_setup_and_chapter_or_thumbnail_urls_are_not_subtitles(self):
        tracks = subtitles.discover('''<video data-setup='{"tracks":[{"src":"/cs", "srclang":"cs"}]}'></video>
          <script>{tracks:[{kind:'thumbnails',file:'/thumbs.vtt'},
          {kind:'chapters',src:'/chapters.vtt'}]};</script>''', PAGE)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['language'], 'cs')

    def test_malformed_url_does_not_hide_valid_tracks(self):
        tracks = subtitles.discover('''<track src="http://[invalid" srclang="cs">
          <script>const bad = 'http://[invalid'; {subtitles:[{src:'/valid.vtt',srclang:'sk'}]};</script>''', PAGE)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['language'], 'sk')

    def test_hls_renditions_and_inband_without_uri(self):
        tracks = subtitles.hls_tracks('''#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,URI="audio.m3u8"
#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",NAME="Czech, CC",LANGUAGE="cs",URI="../cs/index.m3u8?sig=1"
#EXT-X-MEDIA:TYPE=SUBTITLES,LANGUAGE="en",NAME="English"
''', 'https://cdn.example/hls/master.m3u8')
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['language'], 'cs')
        self.assertEqual(tracks[0]['url'], 'https://cdn.example/cs/index.m3u8?sig=1')


class ResolverSubtitleTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.media_headers.return_value = {'Referer': PAGE, 'User-Agent': 'browser'}
        self.hosted = MagicMock()
        self.hosted.resolve.return_value = VIDEO
        self.factory = MagicMock(return_value=self.hosted)

    def test_resolveurl_tracks_keep_language_headers_and_no_extra_page_request(self):
        stream = VIDEO + '|User-Agent=custom&Referer=origin&Cookie=secret'
        self.hosted.resolve.return_value = {'url': stream, 'subs': {
            'en': 'https://elsewhere.example/en.srt', 'cs': SUB + '|X-Test=subtitle'}}
        result = Resolver(self.client, self.factory).resolve(PAGE)
        self.assertEqual(result['url'], stream)
        self.assertEqual([item['language'] for item in result['subtitle_tracks']], ['cs', 'en'])
        self.assertEqual(result['subtitle_tracks'][0]['headers']['User-Agent'], 'custom')
        self.assertEqual(result['subtitle_tracks'][0]['headers']['Cookie'], 'secret')
        self.assertNotIn('Cookie', result['subtitle_tracks'][1]['headers'])
        self.client.fetch_resource.assert_not_called()
        self.factory.assert_called_once_with(PAGE + '$$' + PAGE, subs=True)

    def test_no_resolveurl_subtitles_reuses_wrapper_content(self):
        self.client.fetch.return_value = ('<track src="/cs.srt" srclang="cs"><iframe src="' + PAGE + '">', WRAPPER)
        result = Resolver(self.client, self.factory).resolve(WRAPPER)
        self.assertEqual(result['url'], VIDEO)
        self.assertEqual(result['subtitle_tracks'][0]['language'], 'cs')
        self.client.fetch.assert_called_once()
        self.client.fetch_resource.assert_not_called()

    def test_no_subtitles_inspects_hosted_page_once(self):
        self.client.fetch_resource.return_value = resource('<track data-src="/cs.vtt" srclang="cs">', PAGE)
        result = Resolver(self.client, self.factory).resolve(PAGE)
        self.assertEqual(result['url'], VIDEO)
        self.assertEqual(result['subtitles'], ['https://player.example/cs.vtt'])
        self.client.fetch_resource.assert_called_once()

    def test_byse_parameters_survive_resolveurl_dropping_query(self):
        embed = PAGE + '?' + urlencode({'c1_file': SUB, 'c1_label': 'Czech'})
        result = Resolver(self.client, self.factory).resolve(embed, WRAPPER)
        self.assertEqual(result['url'], VIDEO)
        self.assertEqual(result['subtitles'], [SUB])
        self.assertEqual(result['subtitle_tracks'][0]['language'], 'cs')
        self.factory.assert_called_once_with(embed + '$$' + WRAPPER, subs=True)
        self.client.fetch_resource.assert_not_called()

    def test_byse_wrapper_to_local_subtitle_without_extra_player_get(self):
        embed = PAGE + '?' + urlencode({'c1_file': SUB, 'c1_label': 'CZ-SKtitulky'})
        self.client.fetch.return_value = ('<iframe src="' + embed.replace('&', '&amp;') + '"></iframe>', WRAPPER)
        self.client.fetch_resource.return_value = resource(VTT)
        result = Resolver(self.client, self.factory).resolve(WRAPPER)
        with tempfile.TemporaryDirectory() as profile:
            paths = subtitles.SubtitleCache(self.client, profile).prepare(result)
            self.assertEqual(len(paths), 1)
            self.assertIn('Žluťoučký & kůň', Path(paths[0]).read_text(encoding='utf-8'))
            self.assertEqual(len(Path(paths[0]).name.split('.')), 2)
        self.assertEqual(result['url'], VIDEO)
        self.client.fetch.assert_called_once()
        self.client.fetch_resource.assert_called_once()
        self.assertEqual(self.client.fetch_resource.call_args.args[0], SUB)

    def test_subtitle_failure_or_malformed_provider_metadata_preserves_video(self):
        for value in ({}, {'subs': 123}):
            with self.subTest(value=value):
                self.hosted.resolve.return_value = dict(value, url=VIDEO)
                self.client.fetch_resource.side_effect = TimeoutError('secret-token')
                logs = []
                result = Resolver(self.client, self.factory, log=logs.append).resolve(PAGE)
                self.assertEqual(result['url'], VIDEO)
                self.assertEqual(result['subtitles'], [])
                self.assertNotIn('secret-token', '\n'.join(logs))

    def test_discovery_exception_does_not_change_direct_video(self):
        self.client.fetch.return_value = ('<video src="' + VIDEO + '">', WRAPPER)
        with patch('resources.lib.playback.discover', side_effect=ValueError('private')):
            result = Resolver(self.client).resolve(WRAPPER)
        self.assertTrue(result['url'].startswith(VIDEO + '|'))


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = MagicMock()
        self.client.fetch_resource.return_value = resource()
        self.logs = []
        self.cache = subtitles.SubtitleCache(self.client, self.temp.name, self.logs.append)

    def prepare(self, tracks=None, stream=VIDEO):
        return self.cache.prepare({'url': stream, 'subtitle_tracks': tracks if tracks is not None else
                                  subtitles.resolver_tracks({'cs': SUB}, PAGE)})

    def test_srt_download_uses_local_language_filename_and_atomic_write(self):
        paths = self.prepare()
        self.assertEqual(len(paths), 1)
        path = Path(paths[0])
        self.assertEqual(path.parent, Path(self.temp.name, 'subtitles'))
        self.assertTrue(path.name.endswith('.cs.srt'))
        self.assertEqual(path.read_text(encoding='utf-8'), SRT)
        self.assertEqual(len(list(path.parent.iterdir())), 1)
        call = self.client.fetch_resource.call_args
        self.assertEqual(call.kwargs['referer'], PAGE)
        self.assertEqual(call.kwargs['max_bytes'], subtitles.MAX_BYTES)
        self.assertLessEqual(call.kwargs['timeout'], 8)

    def test_webvtt_to_srt_preserves_timing_multiline_and_text(self):
        self.client.fetch_resource.return_value = resource(VTT)
        paths = self.prepare()
        self.assertEqual(Path(paths[0]).read_text(encoding='utf-8'),
                         '1\n00:00:01,500 --> 00:00:03,250\nŽluťoučký & kůň\nDruhý řádek\n')

    def test_utf16_and_czech_windows_encoding(self):
        for encoding, content_type in [('utf-16', 'text/plain'), ('cp1250', 'text/plain; charset=windows-1250')]:
            with self.subTest(encoding=encoding):
                self.client.fetch_resource.return_value = (SRT.encode(encoding), SUB, headers(content_type))
                paths = self.prepare()
                self.assertEqual(Path(paths[0]).read_text(encoding='utf-8'), SRT)

    def test_html_binary_malformed_and_unsupported_responses_rejected(self):
        for text in ('<html>login required</html>', '\x00\x01binary', 'error',
                     'WEBVTT\n\n00:01.000 --> nonsense\nText',
                     '1\n00:99:01,000 --> 00:00:01,000\nText',
                     '<html>1\n00:00:01,000 --> 00:00:03,000\nText</html>',
                     '<tt>Unsupported TTML</tt>'):
            with self.subTest(text=text):
                self.client.fetch_resource.return_value = resource(text)
                self.assertEqual(self.prepare(), [])
        self.assertEqual(list(Path(self.cache.directory).iterdir()), [])

    def test_http_failure_timeout_and_errors_are_safe_and_best_effort(self):
        for error in (HTTPError(SUB, 403, 'private-token', {}, None), URLError('private-token'),
                      TimeoutError('private-token'), OSError('private-token')):
            with self.subTest(error=type(error).__name__):
                self.client.fetch_resource.side_effect = error
                self.assertEqual(self.prepare(), [])
        logs = '\n'.join(self.logs)
        self.assertNotIn('private-token', logs)
        self.assertNotIn(SUB, logs)
        self.assertNotIn('token=', logs)

    def test_multiple_languages_order_dedup_unknown_and_partial_failure(self):
        tracks = subtitles.resolver_tracks({'en': SUB + '?en', 'slk': SUB + '?sk', 'ces': SUB + '?cs'}, PAGE)
        tracks += subtitles.resolver_tracks([SUB + '?unknown', SUB + '?bad', SUB + '?cs'], PAGE)
        self.client.fetch_resource.side_effect = lambda url, **kw: resource('bad' if url.endswith('?bad') else SRT, url)
        paths = self.prepare(tracks)
        self.assertEqual([Path(path).suffixes[-2:] for path in paths[:3]],
                         [['.cs', '.srt'], ['.sk', '.srt'], ['.en', '.srt']])
        self.assertEqual(len(paths), 4)
        self.assertEqual(len(Path(paths[-1]).name.split('.')), 2)
        self.assertEqual(self.client.fetch_resource.call_count, 5)

    def test_resolveurl_local_subtitles_are_validated_and_copied(self):
        local = Path(self.temp.name, 'resolved.srt')
        local.write_text(SRT, encoding='utf-8')
        paths = self.prepare(subtitles.resolver_tracks({'sk': str(local)}, PAGE))
        self.assertTrue(paths[0].endswith('.sk.srt'))
        self.client.fetch_resource.assert_not_called()

    def test_cleanup_removes_stale_cache_only(self):
        directory = Path(self.cache.directory)
        directory.mkdir()
        stale = directory / ('a' * 64 + '.cs.srt')
        unrelated = directory / 'keep.txt'
        for path in (stale, unrelated):
            path.write_text('old', encoding='utf-8')
            os.utime(path, (time.time() - subtitles.MAX_AGE - 10,) * 2)
        self.prepare()
        self.assertFalse(stale.exists())
        self.assertTrue(unrelated.exists())

    def test_hls_single_segment_and_manifest_headers_preserved(self):
        manifest = 'https://cdn.example/master.m3u8?token=private'
        rendition = 'https://cdn.example/cs/index.m3u8'
        pages = {manifest: '#EXTM3U\n#EXT-X-MEDIA:TYPE=SUBTITLES,LANGUAGE="cs",URI="cs/index.m3u8"',
                 rendition: '#EXTM3U\n#EXTINF:10,\nsubtitle.vtt\n#EXT-X-ENDLIST',
                 'https://cdn.example/cs/subtitle.vtt': VTT}
        self.client.fetch_resource.side_effect = lambda url, **kw: resource(pages[url], url)
        stream = manifest + '|User-Agent=custom&Cookie=private-cookie&Referer=origin'
        paths = self.prepare([], stream)
        self.assertEqual(len(paths), 1)
        self.assertTrue(paths[0].endswith('.cs.srt'))
        first = self.client.fetch_resource.call_args_list[0]
        self.assertEqual(first.kwargs['headers']['Cookie'], 'private-cookie')
        for call in self.client.fetch_resource.call_args_list[1:]:
            self.assertEqual(call.kwargs['headers']['User-Agent'], 'custom')
            self.assertEqual(call.kwargs['headers']['Referer'], 'origin')
            self.assertEqual(call.kwargs['headers']['Cookie'], 'private-cookie')
        self.assertNotIn('private', '\n'.join(self.logs))

    def test_cross_origin_hls_tracks_do_not_inherit_stream_credentials(self):
        manifest = 'https://cdn.example/master.m3u8'
        pages = {manifest: '#EXTM3U\n#EXT-X-MEDIA:TYPE=SUBTITLES,URI="https://other.example/cs.vtt",LANGUAGE="cs"',
                 'https://other.example/cs.vtt': VTT}
        self.client.fetch_resource.side_effect = lambda url, **kw: resource(pages[url], url)
        paths = self.prepare([], manifest + '|Cookie=private&Authorization=secret&User-Agent=custom')
        self.assertEqual(len(paths), 1)
        supplied = self.client.fetch_resource.call_args.kwargs['headers']
        self.assertNotIn('Cookie', supplied)
        self.assertNotIn('Authorization', supplied)
        self.assertEqual(supplied['User-Agent'], 'custom')

    def test_segmented_live_encrypted_and_timestamp_mapped_hls_are_skipped(self):
        for playlist in ('#EXTM3U\n1.vtt\n2.vtt\n#EXT-X-ENDLIST',
                         '#EXTM3U\n1.vtt',
                         '#EXTM3U\n#EXT-X-KEY:METHOD=AES-128\n1.vtt\n#EXT-X-ENDLIST'):
            self.client.fetch_resource.side_effect = None
            self.client.fetch_resource.return_value = resource(playlist, 'https://cdn.example/sub.m3u8')
            self.assertEqual(self.prepare(), [])
        self.client.fetch_resource.side_effect = [
            resource('#EXTM3U\n1.vtt\n#EXT-X-ENDLIST'),
            resource('WEBVTT\nX-TIMESTAMP-MAP=LOCAL:00:00:00.000,MPEGTS:90000\n\n' + VTT)]
        self.assertEqual(self.prepare(), [])

    def test_cache_write_failure_and_request_budget_are_nonfatal(self):
        with patch('resources.lib.subtitles.tempfile.mkstemp', side_effect=OSError('no space')):
            self.assertEqual(self.prepare(), [])
        self.cache.requests = 20
        self.cache.deadline = time.monotonic() + 30
        with self.assertRaisesRegex(ValueError, 'budget'):
            self.cache._get(SUB + '?new', PAGE, {})
        self.cache.requests = 0
        self.cache.deadline = time.monotonic() - 1
        with self.assertRaisesRegex(ValueError, 'budget'):
            self.cache._get(SUB + '?new', PAGE, {})

    def test_recent_identical_resource_does_not_repeat_network_request(self):
        self.cache.deadline = time.monotonic() + 30
        first = self.cache._get(SUB, PAGE, {})
        self.assertEqual(self.cache._get(SUB, PAGE, {}), first)
        self.client.fetch_resource.assert_called_once()

    def test_provider_manifest_response_is_reused_without_extra_network(self):
        result = {'url': 'https://cdn.example/extensionless?token=issued',
                  'mimetype': 'application/vnd.apple.mpegurl', 'subtitle_tracks': [],
                  'http_headers': {'User-Agent': 'custom', 'Referer': PAGE, 'Origin': 'https://player.example'},
                  'manifest_response': resource('#EXTM3U\n#EXT-X-MEDIA:TYPE=SUBTITLES,URI="cs.vtt",LANGUAGE="cs"',
                                                'https://cdn.example/master')}
        paths = self.cache.prepare(result)
        self.assertEqual(len(paths), 1)
        self.client.fetch_resource.assert_called_once()
        call = self.client.fetch_resource.call_args
        self.assertEqual(call.args[0], 'https://cdn.example/cs.vtt')
        self.assertEqual(call.kwargs['headers']['User-Agent'], 'custom')
        self.assertEqual(call.kwargs['headers']['Origin'], 'https://player.example')

    def test_other_supported_text_formats_and_track_limit(self):
        ass = '[Script Info]\nTitle: Example\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hi'
        self.assertEqual(subtitles.validated(ass, 'ass')[1], 'ass')
        self.assertEqual(subtitles.validated('{25}{50}Hello', 'sub')[1], 'sub')
        tracks = subtitles.resolver_tracks([SUB + '?n=' + str(i) for i in range(30)], PAGE)
        self.prepare(tracks)
        self.assertEqual(self.client.fetch_resource.call_count, subtitles.MAX_TRACKS)


class ResourceTransportTests(unittest.TestCase):
    def setUp(self):
        self.client = Client(timeout=17)
        self.response = MagicMock()
        self.response.headers = headers()
        self.response.read.return_value = SRT.encode('utf-8')
        self.response.geturl.return_value = SUB

    def test_bounded_binary_response_encoded_url_headers_and_shared_cookies(self):
        self.client.cookies.set_cookie(Cookie(0, 'session', 'private', None, False,
            'cdn.example', False, False, '/', True, True, None, True, None, None, {}))
        processor = next(handler for handler in self.client.opener.handlers if isinstance(handler, HTTPCookieProcessor))
        self.assertIs(processor.cookiejar, self.client.cookies)
        with patch.object(self.client.opener, 'open') as fetch:
            fetch.return_value.__enter__.return_value = self.response
            content, final, _headers = self.client.fetch_resource(
                'https://cdn.example/české titulky.srt?sig=a%2Fb', referer=PAGE,
                headers={'User-Agent': 'custom'}, timeout=6, max_bytes=1000)
        request = fetch.call_args.args[0]
        processor.http_request(request)
        self.assertEqual(request.get_header('Cookie'), 'session=private')
        self.assertEqual(request.get_header('User-agent'), 'custom')
        self.assertEqual(request.get_header('Referer'), PAGE)
        self.assertIn('%C4%8Desk%C3%A9%20titulky.srt?sig=a%2Fb', request.full_url)
        self.assertEqual(fetch.call_args.kwargs['timeout'], 6)
        self.response.read.assert_called_once_with(1001)
        self.assertEqual(content, SRT.encode('utf-8'))
        self.assertEqual(final, SUB)

    def test_declared_or_actual_oversize_rejected(self):
        for declared in (True, False):
            with self.subTest(declared=declared), patch.object(self.client.opener, 'open') as fetch:
                fetch.return_value.__enter__.return_value = self.response
                self.response.headers = headers()
                if declared:
                    self.response.headers['Content-Length'] = '1001'
                self.response.read.return_value = b'x' * 1001
                with self.assertRaisesRegex(ValueError, 'size limit'):
                    self.client.fetch_resource(SUB, max_bytes=1000)

    def test_cross_origin_redirect_drops_explicit_credentials(self):
        request = Request(SUB, headers={'Cookie': 'private', 'Authorization': 'secret',
                                        'X-Api-Key': 'secret', 'User-Agent': 'custom'})
        request._bombuj_resource = True
        redirect = SafeRedirectHandler().redirect_request(request, None, 302, 'Found', {},
                                                          'https://other.example/sub.srt')
        self.assertIsNone(redirect.get_header('Cookie'))
        self.assertIsNone(redirect.get_header('Authorization'))
        self.assertIsNone(redirect.get_header('X-api-key'))
        self.assertEqual(redirect.get_header('User-agent'), 'custom')


class KodiSubtitleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}
        with patch.dict(sys.modules, cls.kodi):
            spec = importlib.util.spec_from_file_location('subtitle_main_test', ROOT / 'main.py')
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)

    def setUp(self):
        for mock in self.kodi.values():
            mock.reset_mock(return_value=True, side_effect=True)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kodi['xbmcvfs'].translatePath.return_value = self.temp.name
        addon = self.kodi['xbmcaddon'].Addon.return_value
        addon.getAddonInfo.side_effect = lambda key: self.temp.name if key == 'profile' else str(ROOT)
        addon.getSetting.return_value = 'true'
        self.client = Client()
        self.app = self.module.App('plugin://plugin.video.bombuj/', 7, addon, self.client)
        self.item = self.kodi['xbmcgui'].ListItem.return_value

    def test_native_kodi_gets_valid_local_subtitles_before_resolution(self):
        stream = 'https://cdn.example/master.m3u8?token=private|User-Agent=custom&Cookie=secret'
        result = {'url': stream, 'subtitle_tracks': subtitles.resolver_tracks({'cs': SUB}, PAGE)}
        with patch.object(self.module.Resolver, 'resolve', return_value=result), \
                patch.object(self.client, 'fetch_resource', side_effect=[resource('bad manifest'), resource(VTT)]):
            self.app.play(PAGE)
        path = self.item.setSubtitles.call_args.args[0][0]
        self.assertTrue(Path(path).is_file())
        self.assertTrue(path.endswith('.cs.srt'))
        self.item.setPath.assert_called_once_with(stream)
        self.item.setProperty.assert_any_call('inputstream', 'inputstream.adaptive')
        self.item.setProperty.assert_any_call('inputstream.adaptive.manifest_type', 'hls')
        self.kodi['xbmcplugin'].setResolvedUrl.assert_called_once_with(7, True, self.item)
        self.kodi['xbmcvfs'].translatePath.assert_called_once_with(self.temp.name)

    def test_download_or_preparation_failure_still_resolves_video(self):
        result = {'url': VIDEO, 'subtitle_tracks': subtitles.resolver_tracks({'cs': SUB}, PAGE)}
        with patch.object(self.module.Resolver, 'resolve', return_value=result), \
                patch.object(self.client, 'fetch_resource', side_effect=TimeoutError('secret')):
            self.app.play(PAGE)
        self.item.setSubtitles.assert_not_called()
        self.kodi['xbmcplugin'].setResolvedUrl.assert_called_once_with(7, True, self.item)
        self.kodi['xbmcgui'].Dialog.return_value.notification.assert_not_called()
        self.kodi['xbmcplugin'].setResolvedUrl.reset_mock()
        with patch.object(self.module.Resolver, 'resolve', return_value=result), \
                patch.object(self.module.SubtitleCache, 'prepare', side_effect=ValueError('secret')):
            self.app.play(PAGE)
        self.kodi['xbmcplugin'].setResolvedUrl.assert_called_once_with(7, True, self.item)


class LiveCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('subtitle_live_test', ROOT / 'tools/check_live.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_read_only_check_follows_pages_and_manifests_and_hides_urls(self):
        pages = {PAGE: '<iframe src="/child"></iframe>',
                 'https://player.example/child': '<track src="' + SUB + '" srclang="cs">'
                    '<video src="https://cdn.example/master.m3u8">',
                 'https://cdn.example/master.m3u8': '#EXTM3U\n#EXT-X-MEDIA:TYPE=SUBTITLES,URI="/sk.vtt",LANGUAGE="sk"'}
        client = MagicMock()
        client.fetch_resource.side_effect = lambda url, **kw: resource(pages[url], url)
        output = io.StringIO()
        with patch('sys.stdout', output):
            tracks = self.module.check_subtitles(client, PAGE)
        self.assertEqual([item['language'] for item in tracks], ['cs', 'sk'])
        self.assertEqual(client.fetch_resource.call_count, 3)
        self.assertNotIn('https://', output.getvalue())
        self.assertNotIn(SUB, [call.args[0] for call in client.fetch_resource.call_args_list])

    def test_live_failures_do_not_print_raw_exceptions(self):
        client = MagicMock()
        client.fetch_resource.side_effect = TimeoutError('private-token')
        output = io.StringIO()
        with patch('sys.stdout', output):
            self.assertEqual(self.module.check_subtitles(client, PAGE), [])
        self.assertNotIn('private-token', output.getvalue())
        self.assertIn('1 unavailable pages', output.getvalue())

    def test_read_only_check_finds_byse_parameters_when_provider_page_fails(self):
        embed = PAGE + '?' + urlencode({'c1_file': SUB, 'c1_label': 'Czech'})
        client = MagicMock()
        client.fetch_resource.side_effect = [resource('<iframe src="' + embed + '"></iframe>', WRAPPER),
                                            HTTPError(embed, 403, 'Forbidden', {}, None)]
        with patch('sys.stdout', io.StringIO()):
            tracks = self.module.check_subtitles(client, WRAPPER)
        self.assertEqual([item['url'] for item in tracks], [SUB])
        self.assertEqual(client.fetch_resource.call_count, 2)
        self.assertNotIn(SUB, [call.args[0] for call in client.fetch_resource.call_args_list])


if __name__ == '__main__':
    unittest.main()
