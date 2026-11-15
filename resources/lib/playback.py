# -*- coding: utf-8 -*-
"""Follow normal player wrappers and delegate external hosts to ResolveURL."""
import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from .bombuj import BombujError, Document, absolute, site_url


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
    return list(_urls([node.attrs.get('src', '') for node in Document(text).root.nodes('track')
                       if node.attrs.get('kind', 'subtitles') in ('subtitles', 'captions')], base))


class Resolver:
    def __init__(self, client, hosted_factory=None, choose=None):
        self.client = client
        self.hosted_factory = hosted_factory
        self.choose = choose

    def resolve(self, url, referer=None):
        if not absolute(url, url):
            raise BombujError('Zdroj nemá platnou adresu')
        visited = set()
        return self._resolve(url, referer or url, visited, 0)

    def _resolve(self, url, referer, visited, depth):
        if depth > 6 or url in visited:
            raise BombujError('Přehrávač odkazuje na neplatnou nebo příliš dlouhou smyčku')
        visited.add(url)
        if is_media(url):
            headers = self.client.media_headers(url.split('|', 1)[0], referer)
            return {'url': _with_headers(url, headers), 'subtitles': []}

        if not site_url(url) and self.hosted_factory:
            try:
                hosted = self.hosted_factory(url + '$$' + referer, subs=True)
                if hosted:
                    resolved = hosted.resolve()
                    if not resolved:
                        raise BombujError('Tento zdroj se nepodařilo přehrát. Vyberte jiný přehrávač.')
                    result = resolved if isinstance(resolved, dict) else {'url': resolved}
                    stream = result.get('url', '')
                    if not absolute(stream.split('|', 1)[0], stream.split('|', 1)[0]):
                        raise BombujError('Přehrávač nevrátil platnou adresu videa')
                    subtitles = result.get('subs') or {}
                    if isinstance(subtitles, dict):
                        subtitles = list(subtitles.values())
                    return {'url': stream, 'subtitles': subtitles, 'mimetype': result.get('content-type', '')}
            except BombujError:
                raise
            except Exception as exc:
                # ResolveURL plugins use their own exception hierarchy. Avoid
                # leaking signed links or account tokens in logs/UI messages.
                raise BombujError('Externí přehrávač selhal. Zkuste jiný zdroj nebo aktualizujte ResolveURL.') from exc

        text, final = self.client.fetch(url, referer=referer)
        direct = media_sources(text, final)
        if direct:
            index = 0
            if len(direct) > 1 and self.choose:
                index = self.choose([urlsplit(item).path.rsplit('/', 1)[-1] for item in direct])
                if index < 0:
                    return None
            stream = direct[index]
            return {'url': _with_headers(stream, self.client.media_headers(stream, final)),
                    'subtitles': _subtitles(text, final)}

        embeds = embed_sources(text, final)
        last_error = None
        for target in embeds:
            try:
                return self._resolve(target, final, visited, depth + 1)
            except BombujError as exc:
                last_error = exc
        if last_error:
            raise last_error
        if re.search(r'verify.*human|checking your browser|just a moment|captcha', text, re.I):
            raise BombujError('Zdroj vyžaduje ověření v prohlížeči. Vyberte jiný přehrávač.')
        if not site_url(final) and self.hosted_factory is None:
            raise BombujError('Pro tento přehrávač nainstalujte modul ResolveURL. Postup je v README doplňku.')
        raise BombujError('Tento zdroj neobsahuje podporované video. Vyberte jiný přehrávač.')
