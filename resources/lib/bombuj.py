# -*- coding: utf-8 -*-
"""Public Bombuj catalogue client. No Kodi imports or JavaScript execution."""
import html
from html.parser import HTMLParser
from http.cookiejar import LWPCookieJar, CookieJar
import os
import re
import socket
import ssl
import tempfile
import hashlib
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPCookieProcessor, HTTPRedirectHandler

from .labels import display_text, language_label


FILMS = 'https://www.bombuj.si'
SERIES = 'https://serialy.bombuj.si'
FILM_LIST = FILMS + '/zanre/obr/all.php?page=1&sort=id&title=1&zaner=all'
SERIES_LIST = SERIES + '/zoznam-serialov/podla-zanru/'
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0'
SITE_HOSTS = {'bombuj.si', 'www.bombuj.si', 'serialy.bombuj.si'}
VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}


class BombujError(Exception):
    """An error suitable for display in a notification."""


class Transient(BombujError):
    pass


class SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        target = urlsplit(new_url)
        if (target.scheme not in ('http','https') or not target.hostname or target.username or
                (urlsplit(request.full_url).scheme == 'https' and target.scheme != 'https')):
            raise BombujError('Neplatné přesměrování')
        if getattr(request, '_bombuj_credentials', False):
            parts = urlsplit(new_url)
            if parts.scheme != 'https' or parts.netloc not in SITE_HOSTS:
                raise BombujError('Web přesměroval přihlášení na neočekávanou adresu')
        redirected = super().redirect_request(request, fp, code, message, headers, new_url)
        if redirected is not None:
            redirected._bombuj_credentials = getattr(request, '_bombuj_credentials', False)
            redirected._bombuj_resource = getattr(request, '_bombuj_resource', False)
            if (urlsplit(request.full_url).netloc != target.netloc or
                    urlsplit(request.full_url).scheme != target.scheme):
                # Explicit player credentials belong to their resource origin.
                # HTTPCookieProcessor will add cookies applicable to the new host.
                for key in list(redirected.headers):
                    if key.lower() not in ('user-agent', 'origin', 'accept', 'accept-language'):
                        redirected.remove_header(key)
        return redirected


def clean(text):
    return re.sub(r'\s+', ' ', html.unescape(text or '')).strip()


def absolute(base, value):
    value = html.unescape(value or '').replace('\\/', '/').strip()
    if not value or value.startswith(('#', 'javascript:', 'data:', 'blob:')):
        return ''
    result = urljoin(base, value)
    parts = urlsplit(result)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        return ''
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ''))


def site_url(url):
    return urlsplit(url).hostname in SITE_HOSTS


class Node:
    def __init__(self, tag='', attrs=None, parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs or []), parent
        self.children = []

    def nodes(self, tag=None, cls=None):
        for child in self.children:
            if isinstance(child, Node):
                if (tag is None or child.tag == tag) and (cls is None or cls in child.attrs.get('class', '').split()):
                    yield child
                yield from child.nodes(tag, cls)

    def text(self):
        if self.tag in ('script', 'style'):
            return ''
        return clean(' '.join(child.text() if isinstance(child, Node) else child for child in self.children))


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.current = self.root
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        # Some listings contain adjacent unclosed anchors/list items.
        if tag in ('a', 'li', 'option'):
            ancestor = self.current
            while ancestor.parent:
                if ancestor.tag == tag:
                    self.current = ancestor.parent
                    break
                if tag == 'li' and ancestor.tag in ('ul', 'ol'):
                    break
                ancestor = ancestor.parent
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        node = self.current
        while node.parent:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


def _kind(url):
    path = urlsplit(url).path
    if re.fullmatch(r'/online-film-[^/]+', path):
        return 'movie'
    if re.fullmatch(r'/serial-[^/]+', path):
        return 'tvshow'
    if re.fullmatch(r'/serial/[^/]+-\d+x\d+', path):
        return 'episode'
    return ''


def _thumbnail(node, base):
    for image in node.nodes('img'):
        value = image.attrs.get('data-src') or image.attrs.get('src') or ''
        if '/covers/' in value:
            return absolute(base, value)
    return ''


def _title(anchor, url):
    for tag in ('h1', 'h2', 'h3', 'b', 'strong'):
        heading = next(anchor.nodes(tag), None)
        if heading and heading.text():
            return heading.text()
    text = anchor.text()
    text = re.sub(r'\s*(?:CZ|SK|EN|EN\s*\+\s*tit)\s*\d*%?\s*$', '', text).strip()
    text = re.sub(r'\s*\d{1,3}%\s*$', '', text).strip()
    if text:
        return text
    slug = urlsplit(url).path.rsplit('/', 1)[-1]
    return re.sub(r'^(?:online-film-|serial-)', '', slug).replace('-', ' ').title()


def _region(root, section):
    if section:
        region = next((node for node in root.nodes() if node.attrs.get('id') == section), None)
        if not region:
            raise BombujError('Na webu chybí očekávaná sekce')
        return region
    return next(root.nodes(cls='cbp-rfgrid'), root)


def parse_listing(text, page_url, kind=None, section=None):
    root = Document(text).root
    region = _region(root, section)
    entries = {}
    for anchor in region.nodes('a'):
        url = absolute(page_url, anchor.attrs.get('href'))
        item_kind = _kind(url) if url and site_url(url) else ''
        if not item_kind or (kind and item_kind != kind):
            continue
        # Header banners advertise unrelated titles; they are not catalogue rows.
        if any('/images/slide/' in image.attrs.get('src', '') or '/images/serial/' in image.attrs.get('src', '')
               for image in anchor.nodes('img')):
            continue
        image = _thumbnail(anchor, page_url)
        title = _title(anchor, url)
        if item_kind == 'episode':
            code = re.search(r'-(\d+)x(\d+)$', urlsplit(url).path)
            parent = anchor.parent
            block = parent
            for _ in range(4):
                if not block:
                    break
                if 'hover_serial' in block.attrs.get('class', '').split():
                    break
                block = block.parent
            show = next((a.text() for a in block.nodes('a') if _kind(absolute(page_url, a.attrs.get('href'))) == 'tvshow'), '') if block else ''
            title = '{}{}×{:02d}'.format(show + ' – ' if show else 'Epizoda ', int(code[1]), int(code[2]))
        entry = {'url': url, 'title': title, 'image': image, 'kind': item_kind}
        if item_kind == 'episode':
            entry.update(season=int(code[1]), episode=int(code[2]), show=show)
        year = re.search(r'(?:^|-)(19\d{2}|20\d{2})(?:$|-)', urlsplit(url).path)
        if year:
            entry['year'] = int(year[1])
        rating = next(anchor.nodes(cls='moviecsfd'), None)
        if rating and re.fullmatch(r'(100|[0-9]{1,2})%',rating.text()):
            entry['rating'] = int(rating.text()[:-1])
        language = next(anchor.nodes(cls='movietype'), None)
        if language:
            entry['language'] = language_label(language.text())
        # The same detail often has separate image and title links. Merge them.
        if url in entries:
            if not entries[url]['image']:
                entries[url]['image'] = image
            if anchor.text() and not title.startswith('Epizoda '):
                entries[url]['title'] = title
        else:
            entries[url] = entry
    return list(entries.values()), _next_page(region if section else root, page_url)


def _next_page(root, page_url):
    current_parts = urlsplit(page_url)
    values = parse_qs(current_parts.query, keep_blank_values=True).get('page', ['1'])
    if len(values) != 1 or not re.fullmatch('[1-9][0-9]{0,3}', values[0]):
        return ''
    current = int(values[0])
    candidates = []
    for anchor in root.nodes('a'):
        url = absolute(page_url, anchor.attrs.get('href'))
        if not url or urlsplit(url).hostname != current_parts.hostname:
            continue
        parts = urlsplit(url)
        # The serial home page also uses /index.php for its pagination.
        same_directory_index = (parts.path == current_parts.path.rstrip('/') + '/index.php' or
                                current_parts.path == parts.path.rstrip('/') + '/index.php')
        if parts.path != current_parts.path and {parts.path, current_parts.path} != {'/', '/index.php'} and not same_directory_index:
            continue
        values = parse_qs(parts.query, keep_blank_values=True).get('page', [])
        if (len(values) == 1 and re.fullmatch('[1-9][0-9]{0,3}', values[0])
                and int(values[0]) == current + 1 and parts.scheme == 'https' and parts.netloc == current_parts.netloc):
            candidates.append(url)
    return candidates[0] if candidates else ''


def parse_genres(text, page_url):
    root = Document(text).root
    result, seen = [], set()
    for option in root.nodes('option'):
        url = absolute(page_url, option.attrs.get('value'))
        if not url or not site_url(url) or 'zaner' not in parse_qs(urlsplit(url).query) or url in seen:
            continue
        seen.add(url)
        result.append({'url': url, 'title': display_text(option.text().strip('- ')), 'kind': 'category'})
    return result


def parse_seasons(text, page_url):
    root = Document(text).root
    result, seen = [], set()
    for anchor in root.nodes('a'):
        url = absolute(page_url, anchor.attrs.get('href'))
        if not url or not site_url(url) or '/epizody/ajax' not in urlsplit(url).path:
            continue
        query = parse_qs(urlsplit(url).query)
        season = query.get('seria', [''])[0]
        if not season.isdigit() or season in seen:
            continue
        seen.add(season)
        result.append({'url': url, 'title': 'Série ' + season, 'season': int(season), 'kind': 'season'})
    return sorted(result, key=lambda item: item['season'])


def parse_detail(text, page_url):
    root = Document(text).root
    metadata = {node.attrs.get('property') or node.attrs.get('name'): node.attrs.get('content', '') for node in root.nodes('meta')}
    title = metadata.get('og:title', '')
    title = re.split(r'\s*\|\s*online', title, flags=re.I)[0]
    heading = next(root.nodes('h1'), None)
    if heading and heading.text():
        title = heading.text()
    return {'title': clean(title), 'plot': clean(metadata.get('description') or metadata.get('og:description')),
            'image': absolute(page_url, metadata.get('og:image')), 'url': page_url,
            'kind': _kind(page_url) or 'movie'}


def parse_sources(text, page_url):
    root = Document(text).root
    result, seen = [], set()
    # Source menus use <li link="...">, grouped under language flags.
    for menu in root.nodes('ul'):
        children = [node for node in menu.nodes('li') if node.attrs.get('link')]
        if not children:
            continue
        language = ''
        parent = menu.parent
        if parent:
            flag = next((img for img in parent.nodes('img') if '/flag/' in img.attrs.get('src', '')), None)
            if flag:
                language = flag.attrs['src'].rsplit('/', 1)[-1].split('.')[0].upper()
            for sibling in parent.children:
                if sibling is menu:
                    break
                if isinstance(sibling, Node) and any('/flag/' in img.attrs.get('src', '') for img in sibling.nodes('img')):
                    language = sibling.text() or language
        for node in children:
            url = absolute(page_url, node.attrs['link'])
            if not url or not site_url(url) or url in seen:
                continue
            seen.add(url)
            name = clean(node.text()) or parse_qs(urlsplit(url).query).get('vh', ['Přehrávač'])[0]
            result.append({'url': url, 'title': display_text(name), 'language': language_label(language), 'vip': 'VIP' in name.upper()})
    return result


def ajax_sources(text, page_url):
    # Read literal request parameters, never eval JavaScript from the page.
    match = re.search(r'''url\s*:\s*["'](prehravace_ajax\.php)["'][\s\S]{0,150}?data\s*:\s*\{([\s\S]*?)\}''', text)
    if not match:
        return ''
    params = dict(re.findall(r'''(\w+)\s*:\s*["']([^"']*)["']''', match[2]))
    return urljoin(page_url, match[1]) + '?' + urlencode(params) if params.get('url') else ''


class Client:
    def __init__(self, profile=None, timeout=25):
        self.timeout = timeout
        self.requests = 0
        self.cancel = lambda: False
        self.owner = None
        self.cookie_path = os.path.join(profile, 'cookies.txt') if profile else None
        self.cookies = LWPCookieJar(self.cookie_path) if profile else CookieJar()
        if self.cookie_path and os.path.isfile(self.cookie_path):
            try:
                # Load the owner marker and cookies from the same atomic snapshot.
                with open(self.cookie_path, encoding='utf-8') as stream:
                    header = stream.readline()
                    if not header.startswith('#LWP-Cookies-'):
                        raise ValueError()
                    marker = stream.readline()
                    if marker.startswith('# Bombuj '):
                        self.owner = marker.strip().split()[-1]
                    self.cookies.load(ignore_discard=True)
                    if not os.path.samestat(os.fstat(stream.fileno()), os.stat(self.cookie_path)):
                        self.cookies.clear()
            except (OSError, ValueError):
                self.cookies.clear()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies), SafeRedirectHandler())

    def fetch(self, url, data=None, referer=None, sensitive=False):
        if not absolute(url, url):
            raise BombujError('Neplatná adresa stránky')
        parts = urlsplit(url)
        url = urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe='/%:@'),
                          quote(parts.query, safe='=&%+/:?@'), ''))
        headers = {'User-Agent': USER_AGENT, 'Accept-Language': 'cs-CZ,sk;q=0.9,en;q=0.5', 'Accept': '*/*'}
        if referer:
            headers['Referer'] = referer
        body = urlencode(data).encode('utf-8') if data is not None else None
        if body is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'
        if sensitive and (parts.scheme != 'https' or parts.netloc not in SITE_HOSTS):
            raise BombujError('Neočekávaný cíl požadavku')
        if self.cancel():
            raise BombujError('Načítání zrušeno')
        self.requests += 1
        request = Request(url, data=body, headers=headers)
        request._bombuj_credentials = sensitive
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(4194305)
                if len(raw) > 4194304:
                    raise BombujError('Příliš velká stránka')
                try:
                    content = raw.decode(response.headers.get_content_charset() or 'utf-8', 'replace')
                except LookupError:
                    content = raw.decode('utf-8','replace')
                final_url = response.geturl()
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise BombujError('Server přístup odmítl. Zdroj může vyžadovat přihlášení nebo ověření v prohlížeči.') from exc
            raise BombujError('Server vrátil chybu HTTP {}'.format(exc.code)) from exc
        except (URLError, OSError, socket.timeout) as exc:
            if isinstance(getattr(exc, 'reason', exc), ssl.SSLError):
                raise BombujError('Nelze ověřit zabezpečení spojení') from exc
            raise Transient('Stránku se nepodařilo načíst. Zkontrolujte připojení a zkuste to znovu.') from exc
        self.save_cookies()
        return content, final_url

    def bind(self, username):
        owner = hashlib.sha256(username.strip().encode()).hexdigest()
        if self.owner is not None and owner != self.owner:
            self.clear_site_cookies()
        self.owner = owner

    def save_cookies(self):
        if self.cookie_path:
            try:
                os.makedirs(os.path.dirname(self.cookie_path), exist_ok=True)
                handle, tmp = tempfile.mkstemp(dir=os.path.dirname(self.cookie_path))
                try:
                    with os.fdopen(handle,'w',encoding='utf-8') as stream:
                        stream.write('#LWP-Cookies-2.0\n')
                        if self.owner:
                            stream.write('# Bombuj '+self.owner+'\n')
                        stream.write(self.cookies.as_lwp_str(ignore_discard=True))
                    os.replace(tmp,self.cookie_path)
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
            except OSError:
                pass

    def fetch_resource(self, url, referer=None, headers=None, timeout=8, max_bytes=5 * 1024 * 1024):
        """Bounded binary GET for subtitle resources, using the existing cookie session."""
        if not absolute(url, url):
            raise BombujError('Neplatná adresa titulků')
        parts = urlsplit(url)
        encoded = urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe='/%:@'),
                             quote(parts.query, safe='=&%+/:?@'), ''))
        request_headers = {'User-Agent': USER_AGENT, 'Accept': '*/*'}
        if referer:
            request_headers['Referer'] = referer
        request_headers.update(headers or {})
        if self.cancel():
            raise BombujError('Načítání zrušeno')
        self.requests += 1
        request = Request(encoded, headers=request_headers)
        request._bombuj_resource = True
        with self.opener.open(request, timeout=min(self.timeout, timeout)) as response:
            length = response.headers.get('Content-Length', '')
            if length.isdigit() and int(length) > max_bytes:
                raise ValueError('subtitle size limit')
            content = response.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise ValueError('subtitle size limit')
            result = (content, response.geturl(), response.headers)
        self.save_cookies()
        return result

    def clear_site_cookies(self):
        for cookie in list(self.cookies):
            domain = cookie.domain.lstrip('.')
            if domain == 'bombuj.si' or domain.endswith('.bombuj.si'):
                self.cookies.clear(cookie.domain, cookie.path, cookie.name)
        self.save_cookies()

    def listing(self, url, kind=None, section=None):
        self._require_site(url)
        text, final = self.fetch(url)
        self._require_site(final)
        items, more = parse_listing(text, final, kind, section)
        if not items and not section and 'cbp-rfgrid' not in text and not re.search('žádné|žiadne|nenalezen', text, re.I):
            raise BombujError('Strukturu katalogu nelze rozpoznat')
        return items, more

    def seasons(self, url):
        self._require_site(url)
        text, final = self.fetch(url)
        return parse_seasons(text, final), parse_detail(text, final)

    def genres(self):
        text, final = self.fetch(FILM_LIST)
        return parse_genres(text, final)

    def search(self, query, scope='all'):
        result, seen = [], set()
        self.search_errors = []
        attempted = 0
        for base, kind in ((FILMS, 'movie'), (SERIES, 'tvshow')):
            if scope not in ('all', kind):
                continue
            attempted += 1
            try:
                text, final = self.fetch(base + '/4154q37rpc4dsvbp.php', data={'queryString': query}, referer=base + '/')
                entries, _next = parse_listing(text, final, kind=kind)
            except (BombujError, ValueError):
                self.search_errors.append('filmy' if kind == 'movie' else 'seriály')
                continue
            for entry in entries:
                if entry['url'] not in seen:
                    result.append(entry)
                    seen.add(entry['url'])
        if len(self.search_errors) == attempted:
            raise BombujError('Vyhledávání není dostupné')
        return result

    def sources(self, url):
        self._require_site(url)
        text, final = self.fetch(url)
        detail = parse_detail(text, final)
        result = parse_sources(text, final)
        if not result:
            ajax = ajax_sources(text, final)
            if ajax:
                fragment, _ = self.fetch(ajax, referer=final)
                result = parse_sources(fragment, final)
        return result, detail

    def media_headers(self, url, referer):
        request = Request(url)
        self.cookies.add_cookie_header(request)
        result = {'User-Agent': USER_AGENT, 'Referer': referer}
        cookie = request.get_header('Cookie')
        if cookie:
            result['Cookie'] = cookie
        return result

    @staticmethod
    def _require_site(url):
        p = urlsplit(url)
        if p.scheme != 'https' or p.netloc not in SITE_HOSTS or '/login/' in p.path:
            raise BombujError('Adresa není součástí katalogu Bombuj')
