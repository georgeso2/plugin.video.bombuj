# -*- coding: utf-8 -*-
"""Best-effort subtitle discovery and bounded local caching. Never executes scripts."""
import hashlib
import html
import json
import os
import re
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit

from .bombuj import Document, absolute


MAX_BYTES = 5 * 1024 * 1024
MAX_TRACKS = 12
MAX_AGE = 7 * 24 * 3600
EXTENSIONS = {'srt', 'vtt', 'ass', 'ssa', 'sub', 'ttml', 'dfxp', 'smi'}
SUB_KEYS = {'tracks', 'texttracks', 'captions', 'subtitles', 'subtitle', 'subs',
            'subtitleurl', 'subtitle_url', 'caption', 'captionurl'}
LANGUAGE_CODES = set(('aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy '
                      'da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu '
                      'hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la '
                      'lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny '
                      'oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss '
                      'st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi '
                      'yo za zh zu').split())
TOKEN = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|//[^\n]*|/\*[\s\S]*?\*/|[A-Za-z_$][\w$-]*|[{}\[\]:,]|[^\s]''')
STAMP = r'(?:(\d{1,3}):)?(\d{2}):(\d{2})[.,](\d{3})'
TIMING = re.compile(r'^' + STAMP + r'\s+-->\s+' + STAMP + r'(?:\s+.*)?$')


def language(value):
    value = str(value or '').strip().lower()
    aliases = {'cz': 'cs', 'ces': 'cs', 'cze': 'cs', 'czech': 'cs', 'čeština': 'cs',
               'česky': 'cs', 'české': 'cs', 'slk': 'sk', 'slo': 'sk', 'slovak': 'sk',
               'slovenčina': 'sk', 'slovensky': 'sk', 'eng': 'en', 'english': 'en'}
    value = aliases.get(value, value)
    if re.fullmatch(r'[a-z]{2,3}(?:[-_][a-z0-9]{2,8})*', value) and value not in ('und', 'off'):
        return value.replace('_', '-')
    return ''


def ordered(tracks):
    by_url = {}
    for item in tracks:
        previous = by_url.get(item['url'])
        if previous is None or (not previous['language'] and item['language']):
            by_url[item['url']] = dict(item)
    return sorted(by_url.values(), key=lambda item: {'cs': 0, 'sk': 1}.get(item['language'].split('-')[0], 2))


def inherit_headers(item, source, headers):
    """Use player request context without forwarding credentials to other origins."""
    existing = {key.lower() for key in item['headers']}
    same_origin = (urlsplit(source).scheme, urlsplit(source).netloc) == (
        urlsplit(item['url']).scheme, urlsplit(item['url']).netloc)
    for key, value in headers.items():
        public = key.lower() in ('user-agent', 'referer', 'origin')
        credentials = key.lower() in ('cookie', 'authorization') or key.lower().startswith('x-')
        if key.lower() not in existing and (public or (same_origin and credentials)):
            item['headers'][key] = value


def _format(url):
    try:
        return urlsplit(url.split('|', 1)[0]).path.rsplit('.', 1)[-1].lower()
    except ValueError:
        return ''


def track(value, base, lang='', label='', headers=None):
    if not isinstance(value, str):
        return None
    raw, _sep, encoded = value.partition('|')
    try:
        url = absolute(base, raw)
    except ValueError:
        return None
    if not url:
        return None
    extra = dict(headers or {})
    extra.update(dict(parse_qsl(encoded, keep_blank_values=True)))
    label_lang = language(label)
    if label_lang.split('-')[0] not in LANGUAGE_CODES:
        label_lang = ''
    return {'url': url, 'language': language(lang) or label_lang,
            'label': str(label or ''), 'referer': base, 'headers': extra}


def resolver_tracks(values, base):
    """Keep ResolveURL's language mapping, URL headers and legacy URL lists."""
    result = []
    if isinstance(values, str):
        values = [values]
    entries = values.items() if isinstance(values, dict) else (('', item) for item in (values or []))
    for lang, value in entries:
        if isinstance(value, dict):
            item = track(value.get('file') or value.get('src') or value.get('url'), base,
                         value.get('language') or value.get('srclang') or lang,
                         value.get('label', ''), value.get('headers'))
        elif isinstance(value, str) and os.path.isfile(value):
            result.append({'url': value, 'language': language(lang), 'label': '',
                           'referer': base, 'headers': {}, 'local': True})
            continue
        else:
            item = track(value, base, lang)
        if item:
            result.append(item)
    return ordered(result)


def url_tracks(url, referer=None):
    """Read Byse/Filemoon remote captions passed in the embed URL.

    ResolveURL normalizes host URLs and may discard cN_file/cN_label parameters.
    Read them from the original link; no provider API or script execution needed.
    """
    try:
        params = {key.lower(): value for key, value in parse_qsl(urlsplit(url).query)}
    except ValueError:
        return []
    result = []
    for key in ('sub_url', 'sub_file'):
        item = track(params.get(key), url, params.get('sub_lang'), params.get('sub_label'))
        if item:
            item['referer'] = referer or url
            result.append(item)
    for key, value in params.items():
        match = re.fullmatch(r'(c\d+)_file', key)
        if not match:
            continue
        prefix = match[1]
        item = track(value, url, params.get(prefix + '_lang') or params.get(prefix + '_language'),
                     params.get(prefix + '_label'))
        if item:
            item['referer'] = referer or url
            result.append(item)
    return ordered(result)


def _string(token):
    if token.startswith('"'):
        try:
            return json.loads(token)
        except ValueError:
            pass
    # Only literal escape sequences; no eval, interpolation or executable expressions.
    def escape(match):
        value = match[1]
        if value.startswith(('u', 'x')):
            return chr(int(value[1:], 16))
        return {'n': '\n', 'r': '\r', 't': '\t'}.get(value, value)
    return re.sub(r'\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)', escape, token[1:-1])


def _objects(text):
    """Read a small JSON/JS literal subset with a structural stack.

    Unknown expressions are ignored. Objects in setup({...}), JSON scripts and
    Video.js addRemoteTextTrack({...}) all share this literal representation.
    """
    stack = []
    for match in TOKEN.finditer(text[:2 * 1024 * 1024]):
        token = match[0]
        if token.startswith(('//', '/*')):
            continue
        if token in ('{', '['):
            if len(stack) >= 64:
                return
            stack.append([{} if token == '{' else [], None, False])
        elif token in ('}', ']'):
            if not stack:
                continue
            value, _key, _ready = stack.pop()
            yield value
            if stack:
                parent, key, ready = stack[-1]
                if isinstance(parent, list):
                    parent.append(value)
                elif ready and key:
                    parent[key] = value
                stack[-1][1:] = [None, False]
        elif stack:
            parent, key, ready = stack[-1]
            if token == ':':
                stack[-1][2] = True
            elif token == ',':
                stack[-1][1:] = [None, False]
            else:
                value = _string(token) if token.startswith(('"', "'")) else token
                if isinstance(parent, list):
                    if token.startswith(('"', "'")):
                        parent.append(value)
                elif ready:
                    if token.startswith(('"', "'")):
                        parent[key] = value
                    stack[-1][1:] = [None, False]
                else:
                    stack[-1][1] = value.lower()


def discover(text, base):
    result = url_tracks(base)
    excluded = set()

    def add(value, lang='', label=''):
        item = track(value, base, lang, label)
        if item:
            result.append(item)

    root = Document(text).root
    for node in root.nodes():
        if node.tag == 'iframe' or node.attrs.get('data-original-tag') == 'iframe':
            try:
                embed = absolute(base, node.attrs.get('src') or node.attrs.get('data-src'))
                result.extend(url_tracks(embed, base))
            except ValueError:
                continue
    for node in root.nodes('track'):
        if node.attrs.get('kind', 'subtitles').lower() in ('subtitles', 'captions'):
            add(node.attrs.get('src') or node.attrs.get('data-src'),
                node.attrs.get('srclang') or node.attrs.get('lang'), node.attrs.get('label'))
    for node in root.nodes('a'):
        value = node.attrs.get('href', '')
        if _format(value) in EXTENSIONS:
            add(value, node.attrs.get('hreflang'))

    def walk(value, context=False, lang=''):
        if isinstance(value, dict):
            kind = str(value.get('kind', '')).lower()
            src = value.get('file') or value.get('src') or value.get('url')
            if isinstance(src, str) and kind in ('thumbnails', 'chapters', 'metadata'):
                excluded.add(absolute(base, src))
            if isinstance(src, str) and (kind in ('captions', 'subtitles') or
                                        (context and kind not in ('thumbnails', 'chapters', 'metadata')) or
                                        (not kind and _format(src) in EXTENSIONS)):
                add(src, value.get('srclang') or value.get('language') or value.get('lang') or lang,
                    value.get('label') or value.get('name'))
            for key, child in value.items():
                if isinstance(child, (dict, list)):
                    walk(child, key in SUB_KEYS or context, language(key) if context else lang)
                elif isinstance(child, str) and (key in SUB_KEYS or (context and not src and language(key))):
                    add(child, language(key) if context else lang)
        elif isinstance(value, list):
            for child in value:
                if isinstance(child, str) and context:
                    add(child, lang)
                else:
                    walk(child, context, lang)

    scripts = [''.join(child for child in node.children if isinstance(child, str))
               for node in root.nodes('script')]
    for node in root.nodes():
        scripts.extend(value for key, value in node.attrs.items()
                       if key in ('data-setup', 'data-config', 'data-player') and value)
    if not re.search(r'<[a-zA-Z][\w-]*(?:\s|>)', text):
        scripts.append(text)
    for script in scripts:
        for value in _objects(script):
            walk(value)
        # Standalone literal subtitle URLs, including JS variables.
        for match in re.finditer(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''', script, re.X):
            value = html.unescape(_string(match[0]))
            if _format(value) in EXTENSIONS:
                add(value)
    return ordered([item for item in result if item['url'] not in excluded])


def hls_tracks(text, base):
    result = []
    if not text.lstrip().startswith('#EXTM3U'):
        return result
    for line in text.splitlines():
        if not line.startswith('#EXT-X-MEDIA:'):
            continue
        attrs = dict((key, quoted or plain)
                     for key, quoted, plain in re.findall(r'([A-Z0-9-]+)=(?:"([^"]*)"|([^,]*))', line))
        if attrs.get('TYPE') == 'SUBTITLES':
            item = track(attrs.get('URI'), base, attrs.get('LANGUAGE'), attrs.get('NAME'))
            if item:
                result.append(item)
    return ordered(result)


def decode(content, headers):
    charset = headers.get_content_charset() if hasattr(headers, 'get_content_charset') else None
    candidates = ['utf-8-sig']
    if content.startswith((b'\xff\xfe', b'\xfe\xff')):
        candidates.insert(0, 'utf-16')
    if charset:
        candidates.append(charset)
    candidates.extend(['cp1250', 'cp1252'])
    for encoding in candidates:
        try:
            return content.decode(encoding)
        except (UnicodeError, LookupError):
            continue
    raise ValueError('unsupported subtitle encoding')


def _milliseconds(groups):
    hours, minutes, seconds, millis = groups
    if int(minutes) >= 60 or int(seconds) >= 60:
        raise ValueError('invalid subtitle timing')
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(millis)


def _stamp(millis):
    seconds, millis = divmod(millis, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return '{:02d}:{:02d}:{:02d},{:03d}'.format(hours, minutes, seconds, millis)


def validated(text, hint=''):
    text = text.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n').strip()
    if not text or '\x00' in text or re.search(r'<(?:!doctype|html|head|body|script)\b', text, re.I):
        raise ValueError('empty, binary or HTML subtitle response')
    is_vtt = text.startswith('WEBVTT')
    if is_vtt or hint in ('srt', 'vtt') or '-->' in text:
        cues = []
        for block in re.split(r'\n\s*\n', text):
            lines = block.splitlines()
            if is_vtt and lines and (lines[0].startswith(('WEBVTT', 'NOTE', 'STYLE', 'REGION'))):
                continue
            index = next((i for i, line in enumerate(lines[:2]) if '-->' in line), None)
            if index is None:
                continue
            match = TIMING.fullmatch(lines[index].strip())
            if not match or not lines[index + 1:]:
                raise ValueError('malformed subtitle cue')
            start, end = _milliseconds(match.groups()[:4]), _milliseconds(match.groups()[4:])
            if end <= start:
                raise ValueError('invalid subtitle duration')
            payload = '\n'.join(lines[index + 1:])
            if is_vtt:
                payload = re.sub(r'<(?:\d{2}:)?\d{2}:\d{2}\.\d{3}>', '', payload)
                payload = re.sub(r'</?(?:c(?:\.[^ >]+)?|v|lang)(?:\s+[^>]*)?>', '', payload)
                payload = html.unescape(payload)
            cues.append('{}\n{} --> {}\n{}'.format(len(cues) + 1, _stamp(start), _stamp(end), payload))
        if not cues:
            raise ValueError('no subtitle cues')
        return '\n\n'.join(cues) + '\n', 'srt'
    if hint in ('ass', 'ssa') and '[Events]' in text and re.search(r'^Dialogue:', text, re.M):
        return text + '\n', hint
    if hint == 'sub' and re.search(r'^\{\d+\}\{\d+\}.+', text, re.M):
        return text + '\n', 'sub'
    raise ValueError('unsupported subtitle format')


def preferred(tracks, codes):
    if not codes:
        return tracks
    return [t for code in dict.fromkeys(codes) for t in tracks if t['language'].split('-')[0] == code]


def select_track(player, addon, audio):
    if audio == 'cs' and addon.getSetting('sub_czech') == 'true':
        player.showSubtitles(False)
    elif audio in ('sk','en') and addon.getSetting('sub_foreign') == 'true':
        languages = [language(x).split('-')[0] for x in player.getAvailableSubtitleStreams()]
        for key in ('sub1','sub2'):
            code = addon.getSetting(key)
            if code and code in languages:
                player.setSubtitleStream(languages.index(code))
                player.showSubtitles(True)
                break


class SubtitleCache:
    """At most 12 tracks, 20 requests and 30 seconds of best-effort preparation."""
    def __init__(self, client, profile, log=None):
        self.client = client
        self.directory = os.path.join(profile, 'subtitles')
        self.log = log or (lambda message: None)
        self.responses = {}
        self.deadline = 0
        self.skip = lambda: False
        self.codes = []
        self.autoclean = True
        self.network = 0
        self.requests = 0

    def _get(self, url, referer, headers):
        key = (url, referer, tuple(sorted(headers.items())))
        if key in self.responses:
            return self.responses[key]
        remaining = self.deadline - time.monotonic()
        if self.requests >= 20 or remaining <= 0 or self.skip():
            raise ValueError('subtitle request budget exhausted')
        self.requests += 1
        before = time.monotonic()
        result = self.client.fetch_resource(url, referer=referer, headers=headers,
                                            timeout=min(8, remaining), max_bytes=MAX_BYTES)
        self.network += time.monotonic()-before
        # Keep memory bounded on TV devices while reusing recently read resources.
        if len(self.responses) >= 2:
            self.responses.pop(next(iter(self.responses)))
        self.responses[key] = result
        return result

    def _cleanup(self, all_files=False):
        now = time.time()
        for entry in os.scandir(self.directory):
            if re.fullmatch(r'[0-9a-f]{64}(?:\.[a-z0-9-]+)?\.(?:srt|ass|ssa|sub)', entry.name) or entry.name.startswith('subtitle-'):
                if entry.is_file(follow_symlinks=False) and (all_files or now - entry.stat().st_mtime > MAX_AGE):
                    os.unlink(entry.path)

    def prepare(self, result):
        paths = []
        before = time.monotonic()
        self.network = 0
        self.deadline = result.get('_deadline', before + 30)
        self.requests = 0
        self.responses.clear()
        self.log('Subtitle discovery started')
        try:
            os.makedirs(self.directory, exist_ok=True)
            if self.autoclean:
                self._cleanup()
            tracks = result.get('subtitle_tracks')
            if tracks is None:
                tracks = resolver_tracks(result.get('subtitles'), result['url'].split('|', 1)[0])
            tracks = list(tracks)
            stream, _sep, encoded = result['url'].partition('|')
            stream_headers = dict(result.get('http_headers') or {})
            stream_headers.update(dict(parse_qsl(encoded, keep_blank_values=True)))
            if _format(stream) == 'm3u8' or 'mpegurl' in result.get('mimetype', '').lower():
                try:
                    response = result.get('manifest_response')
                    if response is None:
                        response = self._get(stream, stream_headers.get('Referer', stream), stream_headers)
                    content, final, headers = response
                    manifest_tracks = hls_tracks(decode(content, headers), final)
                    for item in manifest_tracks:
                        inherit_headers(item, stream, stream_headers)
                    tracks.extend(manifest_tracks)
                except Exception:
                    self.log('Subtitle manifest discovery failed (HTTP, timeout or invalid response)')
            tracks = preferred(ordered(tracks),self.codes)
            self.log('Subtitle tracks discovered: {}'.format(len(tracks)))
            for item in tracks[:MAX_TRACKS]:
                if self.skip() or time.monotonic() >= self.deadline:
                    break
                try:
                    path = self._download(item)
                    if path not in paths:
                        paths.append(path)
                    self.log('Subtitle download succeeded: format={}, language={}'.format(
                        path.rsplit('.', 1)[-1], item['language'] or 'unknown'))
                except Exception as exc:
                    # Fixed messages only. Exception text and URLs can contain credentials.
                    if isinstance(exc, HTTPError) and isinstance(exc.code, int):
                        reason = 'HTTP {}'.format(exc.code)
                    elif isinstance(exc, TimeoutError):
                        reason = 'request timed out'
                    elif isinstance(exc, URLError):
                        reason = 'network error'
                    else:
                        reason = 'unsupported or malformed content' if isinstance(exc, ValueError) else 'HTTP, timeout or cache error'
                    self.log('Subtitle download failed: ' + reason)
        except Exception:
            self.log('Subtitle preparation failed (discovery or cache error)')
        self.log('Subtitle download_ms={} processing_ms={} requests={}'.format(int(self.network*1000), int((time.monotonic()-before-self.network)*1000), self.requests))
        return paths

    def _download(self, item):
        url = item['url']
        headers = item.get('headers', {})
        hint = _format(url)
        self.log('Subtitle candidate: format={}, language={}'.format(
            hint if hint in EXTENSIONS or hint == 'm3u8' else 'unknown', item['language'] or 'unknown'))
        if item.get('local'):
            with open(url, 'rb') as source:
                content = source.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise ValueError('subtitle size limit')
            text = decode(content, {})
        else:
            content, final, response_headers = self._get(url, item['referer'], headers)
            text = decode(content, response_headers)
            hint = _format(final) if _format(final) in EXTENSIONS else hint
            if text.lstrip().startswith('#EXTM3U'):
                # A complete single WebVTT segment needs no clock reconstruction.
                # Segmented/live/encrypted renditions stay in the original video manifest.
                segments = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith('#')]
                if ('#EXT-X-ENDLIST' not in text or len(segments) != 1 or
                        any(marker in text for marker in ('#EXT-X-KEY', '#EXT-X-MAP', '#EXT-X-DISCONTINUITY'))):
                    raise ValueError('unsupported subtitle playlist')
                target = absolute(final, segments[0])
                segment_headers = dict(headers)
                if (urlsplit(target).scheme, urlsplit(target).netloc) != (urlsplit(url).scheme, urlsplit(url).netloc):
                    segment_headers = {key: value for key, value in headers.items()
                                       if key.lower() in ('user-agent', 'referer', 'origin')}
                content, final, response_headers = self._get(target, item['referer'], segment_headers)
                text = decode(content, response_headers)
                if 'X-TIMESTAMP-MAP' in text:
                    raise ValueError('unsupported subtitle clock mapping')
                hint = 'vtt'
        text, extension = validated(text, hint)
        digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
        name = digest + ('.' + item['language'] if item['language'] else '') + '.' + extension
        path = os.path.join(self.directory, name)
        descriptor, temporary = tempfile.mkstemp(prefix='subtitle-', dir=self.directory)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as output:
                output.write(text)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return path
