import importlib.util
from http.cookiejar import Cookie
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib import bombuj
from resources.lib.auth import COLLECTIONS, LOGIN_URL, LoginError, Session, SessionExpired, authenticated_page, login_form


FAV = COLLECTIONS['favourites'][1]
LATER = COLLECTIONS['watchlater'][1]
LOGIN = '''<form method="post"><input type="hidden" name="csrf" value="test-csrf">
<input type="email" name="email"><input type="password" name="pass">
<input type="checkbox" name="autologin" value="1" checked>
<button type="submit" name="btn-login">Prihlásiť</button></form>'''
LIST = '''<div class="cbp-rfgrid"><a href="/online-film-test-2026"><img src="/images/covers/all/test.jpg">Test movie</a>
<a href="https://serialy.bombuj.si/serial-test"><img src="https://serialy.bombuj.si/images/covers/test.jpg">Test series</a></div>
<a href="?page=2">2</a>'''


def cookie(domain, value='session-value', name='PHPSESSID'):
    return Cookie(0, name, value, None, False, domain, domain.startswith('.'), domain.startswith('.'),
                  '/', True, True, None, True, None, None, {}, False)


class FormTests(unittest.TestCase):
    def test_account_settings_have_masked_password_and_login_logout_actions(self):
        root = ET.parse(ROOT / 'resources/settings.xml').getroot()
        settings = {node.get('id'): node for node in root.iter('setting') if node.get('id')}
        self.assertEqual(settings['account_enabled'].get('default'), 'false')
        self.assertEqual(settings['username'].get('default'), '')
        self.assertEqual(settings['password'].get('option'), 'hidden')
        actions = [node.get('action', '') for node in root.iter('setting')]
        self.assertTrue(any('action=login' in action for action in actions))
        self.assertTrue(any('action=logout' in action for action in actions))

    def test_actual_form_field_names_hidden_tokens_and_remember_option(self):
        form = login_form(LOGIN, LOGIN_URL)
        self.assertEqual((form['url'], form['username'], form['password']), (LOGIN_URL, 'email', 'pass'))
        self.assertEqual(form['data'], {'csrf': 'test-csrf', 'autologin': '1', 'btn-login': ''})

    def test_password_and_username_are_not_embedded_in_form_metadata(self):
        self.assertNotIn('pass', login_form(LOGIN, LOGIN_URL)['data'])
        self.assertNotIn('email', login_form(LOGIN, LOGIN_URL)['data'])

    def test_external_or_unencrypted_form_action_is_rejected(self):
        for action in ('https://other.example/login', 'http://www.bombuj.si/login'):
            with self.subTest(action=action), self.assertRaises(LoginError):
                login_form(LOGIN.replace('<form method="post">', '<form method="post" action="' + action + '">'), LOGIN_URL)

    def test_login_redirect_and_http_200_alone_do_not_prove_authentication(self):
        self.assertFalse(authenticated_page(LOGIN, LOGIN_URL, FAV))
        self.assertFalse(authenticated_page(LOGIN, FAV, FAV))
        self.assertFalse(authenticated_page(LIST, 'https://other.example/login/oblubene/', FAV))
        self.assertTrue(authenticated_page(LIST, FAV, FAV))
        self.assertTrue(authenticated_page('<p>Prázdný seznam</p>', FAV + 'index.php', FAV))

    def test_sensitive_redirect_chain_cannot_leave_bombuj_https(self):
        handler = bombuj.SafeRedirectHandler()
        request = Request(LOGIN_URL, data=b'email=test&pass=private')
        request._bombuj_credentials = True
        redirected = handler.redirect_request(request, None, 302, 'Found', {}, bombuj.FILMS + '/')
        self.assertTrue(redirected._bombuj_credentials)
        for target in ('https://other.example/', 'http://www.bombuj.si/'):
            with self.subTest(target=target), self.assertRaises(bombuj.BombujError):
                handler.redirect_request(redirected, None, 302, 'Found', {}, target)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = bombuj.Client(self.temp.name)
        self.session = Session(self.client, self.temp.name)

    def successful_login(self, username='user@example.test', password='private password'):
        def fetch(url, data=None, **kwargs):
            if data is not None:
                self.client.cookies.set_cookie(cookie('.bombuj.si'))
                self.client.save_cookies()
                return '<a href="/logout.php">Odhlásiť</a>', bombuj.FILMS + '/'
            if url == LOGIN_URL:
                return LOGIN, LOGIN_URL
            return LIST, url
        with patch.object(self.client, 'fetch', side_effect=fetch) as request:
            self.assertTrue(self.session.ensure(username, password))
        return request

    def test_login_posts_credentials_only_to_trusted_form_and_checks_protected_page(self):
        request = self.successful_login()
        post = next(call for call in request.call_args_list if call.kwargs.get('data') is not None)
        self.assertEqual(post.args, (LOGIN_URL,))
        self.assertEqual(post.kwargs['data']['email'], 'user@example.test')
        self.assertEqual(post.kwargs['data']['pass'], 'private password')
        self.assertTrue(post.kwargs['sensitive'])
        self.assertEqual(request.call_args.args, (FAV,))
        identity = Path(self.temp.name, 'account.json').read_text()
        self.assertNotIn('private password', identity)
        self.assertNotIn('test-csrf', identity)

    def test_valid_saved_cookies_are_reused_after_restart_without_posting_password(self):
        self.successful_login()
        client = bombuj.Client(self.temp.name)
        session = Session(client, self.temp.name)
        self.assertTrue(list(client.cookies))
        with patch.object(client, 'fetch', return_value=(LIST, FAV)) as request:
            self.assertTrue(session.ensure('user@example.test', 'private password'))
        request.assert_called_once_with(FAV)

    def test_failed_login_does_not_authenticate_or_retain_identity(self):
        with patch.object(self.client, 'fetch', return_value=(LOGIN, LOGIN_URL)) as request:
            with self.assertRaisesRegex(LoginError, 'Přihlášení se nezdařilo'):
                self.session.ensure('user@example.test', 'wrong-password')
        self.assertFalse(self.session.has_identity)
        self.assertEqual(list(self.client.cookies), [])
        self.assertEqual(len(request.call_args_list), 3)
        with self.assertRaises(SessionExpired):
            self.session.collection('favourites')

    def test_expired_session_signs_in_again(self):
        self.successful_login()
        with patch.object(self.client, 'fetch', side_effect=[(LOGIN, LOGIN_URL), (LOGIN, LOGIN_URL),
                                                          ('Logged in', bombuj.FILMS + '/'), (LIST, FAV)]) as request:
            self.assertTrue(self.session.ensure('user@example.test', 'private password'))
        self.assertTrue(any(call.kwargs.get('sensitive') for call in request.call_args_list))

    def test_changed_username_cannot_see_previous_accounts_cookies(self):
        self.successful_login()
        def fetch(url, data=None, **kwargs):
            self.assertFalse(any(item.domain.endswith('bombuj.si') for item in self.client.cookies))
            return (LOGIN, LOGIN_URL) if url == LOGIN_URL else (LIST, FAV)
        with patch.object(self.client, 'fetch', side_effect=fetch):
            self.session.ensure('another@example.test', 'another-password')
        self.assertEqual(json.loads(Path(self.temp.name, 'account.json').read_text())['username'], 'another@example.test')

    def test_personal_lists_use_the_two_requested_endpoints_and_support_pagination(self):
        self.successful_login()
        with patch.object(self.client, 'fetch', return_value=(LIST, FAV)) as request:
            entries, next_page = self.session.collection('favourites')
        request.assert_not_called()  # Reuse the protected page just checked.
        self.assertEqual([entry['kind'] for entry in entries], ['movie'])
        self.assertEqual(next_page, FAV + '?page=2')
        with patch.object(self.client, 'fetch', return_value=(LIST, LATER)) as request:
            self.session.collection('watchlater')
        request.assert_called_once_with(LATER)

    def test_expired_collection_is_not_reported_as_an_empty_list(self):
        self.successful_login()
        with patch.object(self.client, 'fetch', return_value=(LOGIN, LOGIN_URL)):
            with self.assertRaises(SessionExpired):
                self.session.collection('watchlater')

    def test_collection_urls_cannot_leave_the_selected_private_list(self):
        self.successful_login()
        for url in ('https://other.example/login/oblubene/', bombuj.FILMS + '/prihlasit.php', LATER):
            with self.subTest(url=url), self.assertRaises(LoginError):
                self.session.collection('favourites', url)

    def test_logout_clears_site_auth_but_preserves_external_player_cookies(self):
        self.successful_login()
        self.client.cookies.set_cookie(cookie('player.example', name='player'))
        self.session.logout()
        client = bombuj.Client(self.temp.name)
        self.assertEqual([item.domain for item in client.cookies], ['player.example'])
        self.assertFalse(Session(client, self.temp.name).has_identity)


class AccountMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}
        with patch.dict(sys.modules, cls.kodi):
            spec = importlib.util.spec_from_file_location('bombuj_auth_main_test', ROOT / 'main.py')
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)

    def setUp(self):
        for mock in self.kodi.values():
            mock.reset_mock(return_value=True, side_effect=True)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kodi['xbmcvfs'].translatePath.return_value = self.temp.name
        self.addon = self.kodi['xbmcaddon'].Addon.return_value
        self.addon.getAddonInfo.return_value = self.temp.name
        self.settings = {'account_enabled': 'true', 'username': 'user@example.test', 'password': 'private password'}
        self.addon.getSetting.side_effect = lambda key: self.settings.get(key, 'false')
        self.addon.setSetting.side_effect = self.settings.__setitem__
        self.app = self.module.App('plugin://plugin.video.bombuj/', 7, self.addon, bombuj.Client(self.temp.name))

    def queries(self):
        return [parse_qs(urlsplit(call.args[1]).query) for call in self.kodi['xbmcplugin'].addDirectoryItem.call_args_list]

    def test_web_lists_only_appear_after_successful_login(self):
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure:
            self.app.run('')
        ensure.assert_not_called()
        self.assertFalse(any('collection' in query for query in self.queries()))
        self.assertNotIn({'action': ['favourites']}, self.queries())
        for action, expected, options in [('movies', ['favourites', 'watchlater'], {}),
                                          ('series', ['series_favourites', 'series_history'], {'site': 'series'})]:
            self.kodi['xbmcplugin'].reset_mock()
            with self.subTest(action=action), patch.object(self.app.session, 'ensure', return_value=True) as ensure:
                self.app.run('action=' + action)
                ensure.assert_called_once_with('user@example.test', 'private password', force=False, **options)
                collections = [query['collection'][0] for query in self.queries() if 'collection' in query]
                self.assertEqual(collections, expected)
                labels = [call.kwargs.get('label') for call in self.kodi['xbmcgui'].ListItem.call_args_list]
                self.assertIn('Oblíbené', labels)

    def test_failed_login_keeps_public_menu_and_hides_web_lists(self):
        with patch.object(self.app.session, 'ensure', side_effect=LoginError('Přihlášení se nezdařilo')):
            self.app.run('action=movies')
        self.assertFalse(any(query.get('action') == ['account_list'] for query in self.queries()))
        self.assertTrue(any(query.get('action') == ['listing'] for query in self.queries()))
        self.kodi['xbmcplugin'].endOfDirectory.assert_called_once_with(7, succeeded=True, cacheToDisc=False)

    def test_disabled_account_never_posts_saved_credentials(self):
        self.settings['account_enabled'] = 'false'
        with patch.object(self.app.session, 'ensure') as ensure:
            self.app.run('')
        ensure.assert_not_called()
        self.assertFalse(any(query.get('action') == ['account_list'] for query in self.queries()))
        self.assertIn({'action': ['library']}, self.queries())
        self.app.run('action=library')
        self.assertIn({'action': ['favourites']}, self.queries())

    def test_disabling_account_clears_a_previously_saved_session(self):
        self.settings['account_enabled'] = 'false'
        self.app.session._save_identity('user@example.test')
        with patch.object(self.app.session, 'logout') as logout:
            self.app.run('')
        logout.assert_called_once()

    def test_force_login_and_logout_settings_actions(self):
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure:
            self.app.run('action=login')
        ensure.assert_called_once_with('user@example.test', 'private password', force=True)
        with patch.object(self.app.session, 'logout') as logout:
            self.app.run('action=logout')
        logout.assert_called_once()
        self.assertEqual(self.settings['account_enabled'], 'false')

    def test_expired_list_retries_login_once_then_displays_entries(self):
        entry = {'url': bombuj.FILMS + '/online-film-test', 'title': 'Test', 'kind': 'movie', 'image': ''}
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure, \
                patch.object(self.app.session, 'collection', side_effect=[SessionExpired('expired'), ([entry], None)]):
            self.app.run('action=account_list&collection=watchlater')
        self.assertEqual(ensure.call_count, 2)
        self.assertTrue(ensure.call_args.kwargs['force'])
        self.assertEqual(self.queries()[0]['action'], ['sources'])


if __name__ == '__main__':
    unittest.main()
