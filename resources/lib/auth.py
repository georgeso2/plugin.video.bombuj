# -*- coding: utf-8 -*-
"""Website accounts and personal movie, series and episode lists."""
import json
import os
import re
import unicodedata
from urllib.parse import parse_qs, urlencode, urlsplit

from .bombuj import BombujError, Document, FILMS, SERIES, SITE_HOSTS, absolute, parse_listing, site_url


LOGIN_URL = 'https://www.bombuj.si/prihlasit.php'
COLLECTIONS = {
    'favourites': ('Oblíbené filmy', 'https://www.bombuj.si/login/oblubene/'),
    'watchlater': ('Zhlédnout později', 'https://www.bombuj.si/login/pozriet-neskor/'),
    'series_favourites': ('Oblíbené seriály', SERIES + '/login/oblubene/'),
    'series_history': ('Zhlédnuté epizody', SERIES + '/login/historia/'),
}
COLLECTION_KINDS = {'favourites': 'movie', 'watchlater': 'movie',
                    'series_favourites': 'tvshow', 'series_history': 'episode'}


def collection_site(collection):
    if collection not in COLLECTIONS:
        raise LoginError('Neznámý osobní seznam')
    return 'series' if collection.startswith('series_') else 'films'


class LoginError(BombujError):
    pass


class SessionExpired(LoginError):
    pass


def empty_collection_page(text):
    """Empty account lists contain demo titles behind a visible empty overlay."""
    pattern = re.compile(r'tento (?:zoznam|seznam) (?:(?:zatial|zatim) )?neobsahuje '
                         r'(?:ziadne|zadne) (?:filmy|serialy|epizody)[.!]?')
    for node in Document(text).root.nodes():
        if node.tag in ('script', 'style', 'head', 'title', 'meta', 'link', 'input', 'img'):
            continue
        message = ''.join(char for char in unicodedata.normalize('NFKD', node.text().lower())
                          if not unicodedata.combining(char))
        if not pattern.fullmatch(message):
            continue
        ancestor = node
        while ancestor:
            attrs = ancestor.attrs
            style = re.sub(r'\s+', '', attrs.get('style', '').lower())
            classes = set(attrs.get('class', '').lower().split())
            if (ancestor.tag in ('a', 'script', 'style', 'template', 'noscript') or
                    'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true' or
                    re.search(r'(?:^|;)(?:display:none|visibility:hidden)(?:!important)?(?:;|$)', style) or
                    classes.intersection(('hidden', 'd-none'))):
                break
            ancestor = ancestor.parent
        else:
            return True
    return False


def movie_url(url):
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.hostname not in ('www.bombuj.si', 'bombuj.si') or
            not re.fullmatch(r'/online-film-[^/]+', parts.path)):
        raise LoginError('Do webového seznamu lze přidat pouze film z Bombuj')
    return FILMS + parts.path


def collection_item(collection, url):
    """Return the canonical detail URL and strictly derived action arguments."""
    site = collection_site(collection)
    if site == 'films':
        canonical = movie_url(url)
        return canonical, {'url': urlsplit(canonical).path[len('/online-film-'):]}
    parts = urlsplit(url)
    pattern = r'/serial-([a-zA-Z0-9_-]+)' if collection == 'series_favourites' else r'/serial/([a-zA-Z0-9_-]+)-(\d+)x(\d+)'
    match = re.fullmatch(pattern, parts.path)
    if parts.scheme != 'https' or parts.hostname != 'serialy.bombuj.si' or not match:
        raise LoginError('Neplatná položka seriálového seznamu')
    data = {'url': match[1]}
    path = parts.path
    if collection == 'series_history':
        data.update(seria=int(match[2]), epizoda=int(match[3]))
        path = '/serial/{}-{}x{}'.format(match[1], int(match[2]), int(match[3]))
    return SERIES + path, data


def deletion_links(text, page_url, collection):
    """Use only deletion URLs actually supplied by the protected list page."""
    expected = urlsplit(COLLECTIONS[collection][1])
    links = {}
    for anchor in Document(text).root.nodes('a'):
        url = absolute(page_url, anchor.attrs.get('href'))
        parts = urlsplit(url)
        if (parts.scheme != 'https' or parts.netloc != expected.netloc or
                parts.path != expected.path + 'delete.php'):
            continue
        args = parse_qs(parts.query)
        required = {'id', 'url', 'seria', 'epizoda'} if collection == 'series_history' else {'id', 'url'}
        if set(args) != required or any(len(values) != 1 for values in args.values()):
            continue
        if not args['id'][0].isdigit() or not re.fullmatch(r'[a-zA-Z0-9_-]+', args['url'][0]):
            continue
        slug = args['url'][0]
        if collection_site(collection) == 'films':
            target = FILMS + '/online-film-' + slug
        elif collection == 'series_favourites':
            target = SERIES + '/serial-' + slug
        else:
            if not all(args[key][0].isdigit() for key in ('seria', 'epizoda')):
                continue
            target = SERIES + '/serial/{}-{}x{}'.format(slug, int(args['seria'][0]), int(args['epizoda'][0]))
        links[target] = url
    return links


def login_form(text, page_url):
    root = Document(text).root
    for form in root.nodes('form'):
        inputs = list(form.nodes('input'))
        password = next((node for node in inputs if node.attrs.get('type', '').lower() == 'password'), None)
        if password is None:
            continue
        username = next((node for node in inputs if node.attrs.get('type', '').lower() == 'email'), None)
        if username is None:
            username = next((node for node in inputs if node.attrs.get('name', '').lower() in
                             ('email', 'username', 'login', 'meno', 'user')), None)
        if username is None or not password.attrs.get('name') or not username.attrs.get('name'):
            raise LoginError('Přihlašovací formulář webu se změnil')
        action = absolute(page_url, form.attrs.get('action') or page_url)
        parts = urlsplit(action)
        if parts.scheme != 'https' or parts.netloc not in SITE_HOSTS:
            raise LoginError('Web vrátil neočekávanou adresu přihlášení')
        if form.attrs.get('method', 'get').lower() != 'post':
            raise LoginError('Web vrátil nepodporovaný přihlašovací formulář')
        data = {node.attrs['name']: node.attrs.get('value', '') for node in inputs
                if node.attrs.get('name') and node.attrs.get('type', '').lower() == 'hidden'}
        for node in inputs:
            if node.attrs.get('name') == 'autologin':
                data['autologin'] = node.attrs.get('value', '1')
        submit = next((node for node in form.nodes() if node.tag in ('button', 'input') and
                       node.attrs.get('name') and node.attrs.get('type', '').lower() == 'submit'), None)
        if submit is not None:
            data[submit.attrs['name']] = submit.attrs.get('value', '')
        return {'url': action, 'data': data, 'username': username.attrs['name'], 'password': password.attrs['name']}
    return None


def authenticated_page(text, final_url, expected_url):
    # A successful HTTP 200 or a session cookie alone does not prove login.
    # Require the protected page itself, not a redirected sign-in form.
    actual, expected = urlsplit(final_url), urlsplit(expected_url)
    def canonical(path):
        path = path.rstrip('/')
        return path[:-10] if path.endswith('/index.php') else path

    return (actual.scheme == 'https' and actual.netloc == expected.netloc and
            canonical(actual.path) == canonical(expected.path) and
            login_form(text, final_url) is None)


class Session:
    def __init__(self, client, profile=None):
        self.client = client
        self.identity_path = os.path.join(profile, 'account.json') if profile else None
        self._username = None
        self._checked_page = None
        self._authenticated = False
        self._series_authenticated = False
        self._series_checked_page = None
        if self.identity_path:
            try:
                with open(self.identity_path, encoding='utf-8') as stream:
                    data = json.load(stream)
                self._username = data.get('username') if isinstance(data, dict) else None
            except (OSError, ValueError):
                pass

    def _save_identity(self, username):
        self._username = username
        if self.identity_path:
            os.makedirs(os.path.dirname(self.identity_path), exist_ok=True)
            temporary = self.identity_path + '.tmp'
            # Credentials stay in Kodi settings; only the account name is kept
            # here to prevent reusing cookies after switching accounts.
            with open(temporary, 'w', encoding='utf-8') as stream:
                json.dump({'username': username}, stream)
            os.replace(temporary, self.identity_path)

    @property
    def has_identity(self):
        return bool(self._username)

    def logout(self):
        self._authenticated = False
        self._checked_page = None
        self._series_authenticated = False
        self._series_checked_page = None
        self.client.owner = None
        self.client.clear_site_cookies()
        self._save_identity(None)

    def _check(self, site='films'):
        url = COLLECTIONS['series_favourites' if site == 'series' else 'favourites'][1]
        text, final = self.client.fetch(url)
        valid = authenticated_page(text, final, url)
        setattr(self, '_series_authenticated' if site == 'series' else '_authenticated', valid)
        setattr(self, '_series_checked_page' if site == 'series' else '_checked_page', (text, final) if valid else None)
        return valid

    def ensure(self, username, password, force=False, site='films'):
        if site not in ('films', 'series'):
            raise LoginError('Neznámá část webu Bombuj')
        username = username.strip()
        if not username or not password:
            self.logout()
            raise LoginError('Vyplňte e-mail a heslo v nastavení účtu Bombuj')
        if self._username != username:
            self.logout()
        self.client.bind(username)
        if self._username == username and not force and self._check(site):
            return True
        login_url = SERIES + '/prihlasit.php' if site == 'series' else LOGIN_URL
        text, final = self.client.fetch(login_url)
        form = login_form(text, final)
        if form is None:
            raise LoginError('Přihlašovací formulář není dostupný')
        data = dict(form['data'])
        data[form['username']] = username
        data[form['password']] = password
        self.client.fetch(form['url'], data=data, referer=final, sensitive=True)
        if not self._check(site):
            # A failure on one host must not discard an already verified
            # session on the other host. Account switches clear both earlier.
            if not self.has_identity:
                self.logout()
            raise LoginError('Přihlášení se nezdařilo. Zkontrolujte e-mail a heslo nebo přihlášení na webu.')
        self._save_identity(username)
        return True

    def collection(self, collection, url=None):
        if collection not in COLLECTIONS:
            raise LoginError('Neznámý osobní seznam')
        expected_url = COLLECTIONS[collection][1]
        url = url or expected_url
        parts, expected = urlsplit(url), urlsplit(expected_url)
        if not site_url(url) or parts.scheme != 'https' or parts.netloc != expected.netloc or parts.path.rstrip('/') not in (
                expected.path.rstrip('/'), expected.path.rstrip('/') + '/index.php'):
            raise LoginError('Neplatná adresa osobního seznamu')
        series = collection_site(collection) == 'series'
        auth_attr = '_series_authenticated' if series else '_authenticated'
        cache_attr = '_series_checked_page' if series else '_checked_page'
        if not getattr(self, auth_attr):
            raise SessionExpired('Pro osobní seznamy se nejprve přihlaste')
        if url == expected_url and collection in ('favourites', 'series_favourites') and getattr(self, cache_attr):
            text, final = getattr(self, cache_attr)
            setattr(self, cache_attr, None)
        else:
            text, final = self.client.fetch(url)
        if not authenticated_page(text, final, url):
            setattr(self, auth_attr, False)
            setattr(self, cache_attr, None)
            raise SessionExpired('Přihlášení vypršelo')
        # Do this before parsing links or pagination: the demo rows on an
        # empty page are neither real memberships nor valid deletion targets.
        if empty_collection_page(text):
            return [], ''
        entries, next_page = parse_listing(text, final, kind=COLLECTION_KINDS[collection])
        deletions = deletion_links(text, final, collection)
        for entry in entries:
            canonical, _args = collection_item(collection, entry['url'])
            if canonical in deletions:
                entry['_delete_url'] = deletions[canonical]
                entry['account_collection'] = collection
        if next_page:
            next_parts = urlsplit(next_page)
            if next_parts.path.rstrip('/') not in (expected.path.rstrip('/'), expected.path.rstrip('/') + '/index.php'):
                next_page = ''
        return entries, next_page

    def _collection_contains(self, collection, url):
        return self._find_collection_entry(collection, url) is not None

    def _find_collection_entry(self, collection, url):
        target, _data = collection_item(collection, url)
        page, visited = None, set()
        # A cached page from before the write cannot confirm its result.
        self._checked_page = None
        self._series_checked_page = None
        while True:
            key = page or COLLECTIONS[collection][1]
            if key in visited or len(visited) >= 200:
                raise LoginError('Nepodařilo se spolehlivě projít osobní seznam')
            visited.add(key)
            entries, page = self.collection(collection, page)
            for entry in entries:
                if entry.get('kind') != COLLECTION_KINDS[collection]:
                    continue
                try:
                    if collection_item(collection, entry['url'])[0] == target:
                        return entry
                except LoginError:
                    continue
            if not page:
                return None

    def add_to_collection(self, collection, url):
        canonical, data = collection_item(collection, url)
        # Treat handlers as potentially toggling membership. Do not repeat an
        # action for an existing item or after an ambiguous response.
        if self._collection_contains(collection, canonical):
            return False
        endpoint = {
            'favourites': FILMS + '/countOblubene.php',
            'watchlater': FILMS + '/countPneskor.php',
            'series_favourites': SERIES + '/serial/countOblubene2.php',
            'series_history': SERIES + '/serial/countPneskor2.php',
        }[collection]
        try:
            self.client.fetch(endpoint + '?' + urlencode(data), referer=canonical, sensitive=True)
            if not self._collection_contains(collection, canonical):
                raise LoginError('Web nepotvrdil přidání do seznamu. Zkontrolujte seznam na webu.')
        except SessionExpired as exc:
            raise LoginError('Po změně vypršelo přihlášení. Před opakováním zkontrolujte seznam na webu.') from exc
        except BombujError as exc:
            raise LoginError('Výsledek změny nelze ověřit. Před opakováním zkontrolujte seznam na webu.') from exc
        return True

    def remove_from_collection(self, collection, url):
        canonical, _args = collection_item(collection, url)
        entry = self._find_collection_entry(collection, canonical)
        if entry is None:
            return False
        delete_url = entry.get('_delete_url')
        if not delete_url:
            raise LoginError('Web u této položky neposkytl rozpoznaný odkaz pro odebrání')
        try:
            self.client.fetch(delete_url, referer=COLLECTIONS[collection][1], sensitive=True)
            if self._collection_contains(collection, canonical):
                raise LoginError('Web nepotvrdil odebrání položky ze seznamu')
        except SessionExpired as exc:
            raise LoginError('Po změně vypršelo přihlášení. Před opakováním zkontrolujte seznam na webu.') from exc
        except BombujError as exc:
            raise LoginError('Výsledek změny nelze ověřit. Před opakováním zkontrolujte seznam na webu.') from exc
        return True
