# -*- coding: utf-8 -*-
"""Follow normal player wrappers and delegate external hosts to ResolveURL."""
import html
import time
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from .bombuj import BombujError, Document, absolute, site_url
from .providers import api_player, browser_challenge, unavailable_player, wrapper_sources
from .subtitles import decode, discover, inherit_headers, ordered, resolver_tracks, url_tracks


def is_media(url):
    return bool(re.search(r'\.(?:m3u8|mp4|webm|mpd)$', urlsplit(url.split('|', 1)[0]).path, re.I))


def _urls(values, base):
    seen = set()
    for value in values:
        url = absolute(base, value)
        if url and url not in seen:
            seen.add(url)
            yield url


def media_sources(text, base):
    root = Document(text).root
    values = [node.attrs.get('src', '') for node in root.nodes() if node.tag in ('source', 'video')]
    values.extend(re.findall(r'''(?:["']?(?:file|src|url|hls)["']?)\s*:\s*["']([^"']+\.(?:m3u8|mp4|webm|mpd)(?:\?[^"']*)?)["']''', text, re.I))
    return [url for url in _urls(values, base) if is_media(url)]


def embed_sources(text, base):
    root = Document(text).root
    values = []
    for node in root.nodes():
        if node.tag == 'iframe' or node.attrs.get('data-original-tag') == 'iframe':
            values.append(node.attrs.get('src') or node.attrs.get('data-src') or '')
    # Some wrappers insert literal iframe markup from an onclick handler.
    values.extend(re.findall(r'''<iframe\b[^>]*\bsrc\s*=\s*["']([^"']+)["']''', text, re.I))
    values.extend(re.findall(r'''(?:window\.)?location(?:\.href)?\s*=\s*["']([^"']+)["']''', text, re.I))
    for meta in root.nodes('meta'):
        if meta.attrs.get('http-equiv', '').lower() == 'refresh':
            match = re.search(r'url\s*=\s*(.+)', meta.attrs.get('content', ''), re.I)
            if match:
                values.append(match[1].strip(' \"\''))
    ignored = ('/comments/', '/cdn-cgi/', 'recaptcha', 'hcaptcha', 'doubleclick', 'googlesyndication')
    return [url for url in _urls(values, base) if not any(word in url.lower() for word in ignored)]


def _with_headers(url, headers):
    base, _sep, encoded = url.partition('|')
    existing = dict(parse_qsl(encoded, keep_blank_values=True))
    keys = {key.lower() for key in existing}
    for key, value in headers.items():
        if key.lower() not in keys:
            existing[key] = value
    return base + ('|' + urlencode(existing) if existing else '')


def _subtitles(text, base):
    return [item['url'] for item in discover(text, base)]


class Resolver:
    def __init__(self, client, hosted_factory=None, choose=None, log=None):
        self.client = client
        self.subs = True
        self.budget = 30
        self.hosted_factory = hosted_factory
        self.choose = choose
        self.log = log or (lambda message: None)

    def resolve(self, url, referer=None):
        if not absolute(url, url):
            raise BombujError('Zdroj nemá platnou adresu')
        visited = set()
        pages = []
        result = self._resolve(url, referer or url, visited, 0, pages)
        if result is None:
            return None
        if not self.subs:
            result.pop('_subtitle_page', None)
            return result
        before = time.monotonic()
        try:
            self.log('Subtitle discovery started on visited player pages')
            tracks = result.get('subtitle_tracks', [])
            if not tracks:
                for text, final in pages:
                    try:
                        tracks.extend(discover(text, final))
                    except Exception:
                        self.log('Subtitle page discovery failed (invalid player configuration)')
                # ResolveURL retrieves its own pages. If it returned no subtitles,
                # preserve caption parameters from its original embed URL before
                # optionally fetching the player through our shared HTTP session.
                player = result.pop('_subtitle_page', None)
                if player:
                    tracks.extend(url_tracks(player[0], player[1]))
                if player and not tracks and player[0] not in {page[1] for page in pages}:
                    try:
                        content, final, headers = self.client.fetch_resource(
                            player[0], referer=player[1], timeout=min(8,self.budget), max_bytes=2 * 1024 * 1024)
                        tracks.extend(discover(decode(content, headers), final))
                    except Exception:
                        self.log('Subtitle player discovery failed (HTTP, timeout or invalid response)')
            result['subtitle_tracks'] = ordered(tracks)
            stream_url, _sep, encoded = result['url'].partition('|')
            stream_headers = dict(parse_qsl(encoded, keep_blank_values=True))
            for item in result['subtitle_tracks']:
                inherit_headers(item, stream_url, stream_headers)
            result['subtitles'] = [item['url'] for item in result['subtitle_tracks']]
            self.log('Subtitle tracks discovered on player pages: {}'.format(len(result['subtitle_tracks'])))
        except Exception:
            self.log('Subtitle discovery failed (invalid player configuration)')
            result.setdefault('subtitle_tracks', [])
        result.pop('_subtitle_page', None)
        result['_deadline'] = before+self.budget
        self.log('Subtitle discovery_ms={}'.format(int((time.monotonic()-before)*1000)))
        return result

    def _resolve(self, url, referer, visited, depth, pages):
        if depth > 6 or url in visited:
            raise BombujError('Přehrávač odkazuje na neplatnou nebo příliš dlouhou smyčku')
        visited.add(url)
        if is_media(url):
            headers = self.client.media_headers(url.split('|', 1)[0], referer)
            return {'url': _with_headers(url, headers), 'subtitles': []}

        if not site_url(url) and self.hosted_factory:
            try:
                hosted = self.hosted_factory(url + '$$' + referer, subs=self.subs)
                if hosted:
                    resolved = hosted.resolve()
                    if not resolved:
                        raise BombujError('Tento zdroj se nepodařilo přehrát. Vyberte jiný přehrávač.')
                    result = resolved if isinstance(resolved, dict) else {'url': resolved}
                    stream = result.get('url', '')
                    if not absolute(stream.split('|', 1)[0], stream.split('|', 1)[0]):
                        raise BombujError('Přehrávač nevrátil platnou adresu videa')
                    # Subtitle metadata is optional even when a provider returns
                    # an unexpected shape. Never turn resolved video into failure.
                    tracks = []
                    try:
                        tracks = resolver_tracks(result.get('subs') or {}, url) if self.subs else []
                    except Exception:
                        self.log('ResolveURL subtitle metadata could not be read')
                    return {'url': stream, 'subtitles': [item['url'] for item in tracks],
                            'subtitle_tracks': tracks, '_subtitle_page': (url, referer),
                            'mimetype': result.get('content-type', '')}
            except BombujError:
                raise
            except Exception as exc:
                # ResolveURL plugins use their own exception hierarchy. Avoid
                # leaking signed links or account tokens in logs/UI messages.
                raise BombujError('Externí přehrávač selhal. Zkuste jiný zdroj nebo aktualizujte ResolveURL.') from exc

        text, final = self.client.fetch(url, referer=referer)
        pages.append((text, final))
        if unavailable_player(text, final):
            raise BombujError('Tento přehrávač je na webu Bombuj označený jako nefunkční. Vyberte jiný zdroj.')
        provider_result = api_player(self.client, text, final) if self.subs else api_player(self.client,text,final,subtitles=False)
        if provider_result:
            return provider_result
        direct = media_sources(text, final)
        if direct:
            index = 0
            if len(direct) > 1 and self.choose:
                index = self.choose([urlsplit(item).path.rsplit('/', 1)[-1] for item in direct])
                if index < 0:
                    return None
            stream = direct[index]
            return {'url': _with_headers(stream, self.client.media_headers(stream, final)),
                    'subtitles': []}

        embeds = embed_sources(text, final)
        if not embeds:
            embeds = wrapper_sources(self.client, text, final)
        last_error = None
        for target in embeds:
            try:
                return self._resolve(target, final, visited, depth + 1, pages)
            except BombujError as exc:
                last_error = exc
        if last_error:
            raise last_error
        if browser_challenge(text):
            raise BombujError('Zdroj vyžaduje ověření v prohlížeči. Vyberte jiný přehrávač.')
        if urlsplit(final).hostname == 'vidlink.pro':
            raise BombujError('VidLink vyžaduje nepodporované podepisování požadavků ve webovém přehrávači. Vyberte jiný zdroj.')
        if not site_url(final) and self.hosted_factory is None:
            raise BombujError('Pro tento přehrávač nainstalujte modul ResolveURL. Postup je v README doplňku.')
        raise BombujError('Tento zdroj neobsahuje podporované video. Vyberte jiný přehrávač.')
