# -*- coding: utf-8 -*-
"""Read-only helpers for public player wrappers; no browser/script execution."""
import json
import re
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from .bombuj import BombujError, Document, absolute
from .subtitles import ordered, resolver_tracks
from .va_codec import decode_streams


WRAPPER_APIS = {
    'vidsrc.sh': {'/vs_src.php'},
    'vaplayer.ru': {'/embed/va_src.php'},
}


def _json_resource(client, url, referer, limit=1024 * 1024):
    content, final, _headers = client.fetch_resource(url, referer=referer, timeout=8, max_bytes=limit)
    return json.loads(content.decode('utf-8-sig')), final


def _config(text, name):
    for match in re.finditer(r'(?:\b(?:var|let|const)\s+|\bwindow\.)' + name + r'\s*=\s*', text):
        try:
            config, _end = json.JSONDecoder().raw_decode(text[match.end():])
        except ValueError:
            continue
        if isinstance(config, dict):
            return config
    return None


def _playlist_urls(content, base):
    text = content.decode('utf-8-sig')
    if not text.lstrip().startswith('#EXTM3U'):
        raise ValueError('not an HLS manifest')
    values = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith('#')]
    values.extend(re.findall(r'\bURI="([^"]+)"', text))
    origin = urlsplit(base)
    urls = []
    for value in values:
        target = absolute(base, value)
        parts = urlsplit(target)
        if (parts.scheme, parts.netloc) != (origin.scheme, origin.netloc):
            raise ValueError('cross-origin tokenized HLS is unsupported')
        urls.append(target)
    return text, list(dict.fromkeys(urls))


def _with_token(url, token):
    """Add this host's grant without re-encoding other signed query parameters."""
    parts = urlsplit(url.replace('__TOKEN__', quote(token, safe='')))
    fields = [field for field in parts.query.split('&') if field and field.split('=', 1)[0] != 'token']
    fields.append('token=' + quote(token, safe=''))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, '&'.join(fields), ''))


def _check_manifest(client, stream, headers, token):
    response = client.fetch_resource(stream, referer=headers['Referer'], headers=headers,
                                     timeout=8, max_bytes=1024 * 1024)
    content, final, _response_headers = response
    origin = (urlsplit(stream).scheme, urlsplit(stream).netloc)
    if (urlsplit(final).scheme, urlsplit(final).netloc) != origin:
        raise ValueError('unexpected stream redirect')
    text, children = _playlist_urls(content, final)
    if '#EXT-X-STREAM-INF:' in text:
        if len(children) > 8:
            raise ValueError('too many HLS variants')
        for child in children:
            target = _with_token(child, token)
            body, child_final, _headers = client.fetch_resource(
                target, referer=headers['Referer'], headers=headers, timeout=8, max_bytes=1024 * 1024)
            if (urlsplit(child_final).scheme, urlsplit(child_final).netloc) != origin:
                raise ValueError('unexpected HLS variant redirect')
            _playlist_urls(body, child_final)
    return response


def api_player(client, text, base, subtitles=True):
    """Use only the playback grant issued to this page/IP by VidSrc/Vidapi."""
    config = _config(text, 'CONFIG')
    if not config:
        return None
    endpoint = config.get('streamDataApiUrl') or config.get('metaApi') or ''
    try:
        endpoint_parts = urlsplit(endpoint) if isinstance(endpoint, str) else None
    except ValueError:
        return None
    if endpoint_parts is None or endpoint_parts.netloc not in ('streamdata.vaplayer.ru', 'data.vidsrc.sh'):
        return None
    if endpoint_parts.scheme != 'https' or endpoint_parts.path != '/api.php':
        return None
    try:
        if config.get('rateLimited'):
            raise BombujError('Přehrávač dočasně omezil počet požadavků. Zkuste to později.')
        grant = config.get('apiToken')
        identity = config.get('mediaId')
        identity_type = config.get('idType')
        kind = config.get('mediaType')
        if not isinstance(grant, str) or not grant or len(grant) > 4096:
            raise BombujError('Přehrávač neposkytl oprávnění k přehrání. Zvolte jiný zdroj.')
        if identity_type not in ('imdb', 'tmdb') or kind not in ('movie', 'tv') or not re.fullmatch(r'(?:tt)?\d+', str(identity)):
            raise ValueError('invalid media identity')
        params = {identity_type: identity, 'type': kind, 'stream_urls': '', 'api_token': grant}
        if kind == 'tv':
            for key in ('season', 'episode'):
                number = config.get(key)
                if not isinstance(number, int) or isinstance(number, bool) or not 0 < number < 10000:
                    raise ValueError('invalid episode identity')
                params[key] = number
        clean_endpoint = urlunsplit((urlsplit(endpoint).scheme, urlsplit(endpoint).netloc, urlsplit(endpoint).path, '', ''))
        payload, _api_final = _json_resource(client, clean_endpoint + '?' + urlencode(params), base)
        if not isinstance(payload, dict) or str(payload.get('status_code')) != '200':
            raise BombujError('Přehrávač odmítl požadavek na video. Zkuste jiný zdroj nebo to zkuste později.')
        data = payload.get('data') or {}
        streams = data.get('stream_urls') if isinstance(data, dict) else None
        if isinstance(streams, str):
            envelope = payload.get('va') or payload.get('vp') or payload.get('vs') or {}
            module_url = envelope.get('wasm_url') if isinstance(envelope, dict) else None
            if not isinstance(module_url, str) or urlsplit(module_url).scheme != 'https' or urlsplit(module_url).netloc != endpoint_parts.netloc:
                raise ValueError('unsupported envelope location')
            module, _final, _headers = client.fetch_resource(module_url, referer=base, timeout=8, max_bytes=65536)
            streams = decode_streams(streams, module)
        if not isinstance(streams, list):
            raise ValueError('missing stream list')
        candidates = []
        for stream in streams[:6]:
            if not isinstance(stream, str):
                continue
            parts = urlsplit(stream)
            if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or '|' in stream:
                continue
            candidates.append(stream)
        if not candidates:
            raise ValueError('no valid streams')
        # The browser obtains this host token once per origin, using the same
        # server-issued grant. No token is minted, forged, refreshed or cast.
        stream = candidates[0]
        parts = urlsplit(stream)
        origin = urlunsplit((parts.scheme, parts.netloc, '', '', ''))
        content, _final, _headers = client.fetch_resource(
            origin + '/generate.php?' + urlencode({'api_token': grant}), referer=base,
            timeout=8, max_bytes=16384)
        token = content.decode('utf-8').strip()
        if token.startswith(('{', '[', '"')):
            value = json.loads(token)
            token = (value.get('token') or value.get('data') or value.get('string') or value.get('result')) if isinstance(value, dict) else value
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,4096}', token):
            raise BombujError('Přehrávač neposkytl platné oprávnění ke streamu. Vyberte jiný zdroj.')
        stream = _with_token(stream, token)
        http_headers = client.media_headers(stream, base)
        http_headers['Origin'] = urlunsplit((urlsplit(base).scheme, urlsplit(base).netloc, '', '', ''))
        result = {'url': stream, 'subtitles': [], 'mimetype': 'application/vnd.apple.mpegurl',
                  'http_headers': http_headers, 'inputstream': True,
                  'manifest_params': urlencode({'token': token}), 'stream_params': urlencode({'token': token})}
        # ISA query properties apply to all child URLs. Check the advertised HLS
        # tree first so a host token is never appended to a foreign origin.
        result['manifest_response'] = _check_manifest(client, stream, http_headers, token)
        if not subtitles:
            return result
        try:
            entries = []
            # Explicit Bombuj captions stay ahead of other equally ranked tracks.
            # Provider subtitle indexes may contain stale URLs (including 404s).
            external = config.get('externalSub')
            if isinstance(external, dict):
                entries.append({'file': external.get('file'), 'language': external.get('lang'), 'label': external.get('label')})
            if isinstance(config.get('subUrl'), str) and config['subUrl']:
                entries.append({'file': config['subUrl']})
            defaults = payload.get('default_subs')
            for value in defaults if isinstance(defaults, list) else []:
                if isinstance(value, dict):
                    entries.append({'url': value.get('url'), 'language': value.get('code'), 'label': value.get('lang')})
            result['subtitle_tracks'] = ordered(resolver_tracks(entries, base))
        except Exception:
            result['subtitle_tracks'] = []
        return result
    except BombujError:
        raise
    except Exception as exc:
        raise BombujError('Zdroj se nepodařilo rozbalit. Přehrávač mohl změnit formát odpovědi nebo odmítnout přístup.') from exc


def wrapper_sources(client, text, base):
    """Follow the iframe URL returned by the player's declared JSON endpoint.

    Only known read-only routes on the current origin are requested. API data is
    parsed as JSON, never executed. Provider errors and signed links stay private.
    """
    origin = urlsplit(base)
    paths = WRAPPER_APIS.get(origin.hostname, set())
    urls, seen = [], set()
    landing = _config(text, 'CFG')
    try:
        if landing and isinstance(landing.get('metaApi'), str) and urlsplit(landing['metaApi']).netloc == 'data.vidsrc.sh':
            target = absolute(base, landing.get('playerUrl'))
            parts = urlsplit(target)
            if ((parts.scheme, parts.netloc) == (origin.scheme, origin.netloc) and
                    parts.path.startswith(('/embed/player/', '/embed/iframe_player/'))):
                urls.append(target)
    except (ValueError, TypeError):
        pass
    if not paths:
        return urls
    for node in Document(text).root.nodes('iframe'):
        value = node.attrs.get('data-api')
        if not value:
            continue
        try:
            endpoint = absolute(base, value)
            parts = urlsplit(endpoint)
        except ValueError:
            continue
        if ((parts.scheme, parts.netloc) != (origin.scheme, origin.netloc) or
                parts.path not in paths or endpoint in seen):
            continue
        seen.add(endpoint)
        if len(seen) > 2:
            break
        try:
            content, final, _headers = client.fetch_resource(endpoint, referer=base,
                                                            timeout=8, max_bytes=1024 * 1024)
            if (urlsplit(final).scheme, urlsplit(final).netloc) != (origin.scheme, origin.netloc):
                raise ValueError('unexpected API redirect')
            payload = json.loads(content.decode('utf-8-sig'))
            source = payload.get('src') if isinstance(payload, dict) else None
            target = absolute(base, source) if isinstance(source, str) else ''
            if not target:
                raise ValueError('missing player URL')
        except Exception as exc:
            raise BombujError('Rozhraní přehrávače nevrátilo platný zdroj. Zkuste jiný přehrávač.') from exc
        if target not in urls:
            urls.append(target)
    return urls


def browser_challenge(text):
    """Look for rendered challenges, excluding mentions in scripts/comments."""
    root = Document(text).root
    if re.search(r'verify.{0,50}human|checking your browser|just a moment', root.text(), re.I):
        return True
    for node in root.nodes():
        if node.tag in ('script', 'style'):
            continue
        classes = set((node.attrs.get('class') or '').lower().split())
        if classes & {'cf-turnstile', 'g-recaptcha', 'h-captcha'}:
            return True
        if (node.attrs.get('id') or '').lower() in ('challenge-form', 'cf-challenge-running'):
            return True
    return False


def unavailable_player(text, url):
    """Bombuj sometimes retains a menu entry whose wrapper explicitly disables it."""
    if urlsplit(url).hostname not in ('bombuj.si', 'www.bombuj.si', 'serialy.bombuj.si'):
        return False
    visible = Document(text).root.text()
    return bool(re.search(r'(?:prehrávač|přehrávač).{0,30}nefunk[čc]n[ýy]', visible, re.I))
