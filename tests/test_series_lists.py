"""Separate site login, correct list types, and verified website actions."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib import bombuj
from resources.lib.auth import COLLECTIONS, LoginError, Session, SessionExpired, collection_item, login_form
import test_auth as auth_tests
import test_lists as list_tests
from test_auth import LOGIN
from test_lists import MOVIE

SHOW = bombuj.SERIES + '/serial-marshals-2026'
EPISODE = bombuj.SERIES + '/serial/marshals-2026-2x5'
SERIES_FAV = COLLECTIONS['series_favourites'][1]
HISTORY = COLLECTIONS['series_history'][1]
SERIES_LOGIN = bombuj.SERIES + '/prihlasit.php'
SERIES_LIST = '''<div class="cbp-rfgrid">
<a href="/serial-marshals-2026">Marshals</a>
<a href="/serial/marshals-2026-2x5">Marshals 2x05</a>
</div><a href="?page=2">2</a>'''


class SeriesSessionTests(unittest.TestCase):
    def setUp(self):
        self.client = bombuj.Client()
        self.session = Session(self.client)
        self.session._username = 'test@example.test'
        self.session._authenticated = True

    def test_series_form_uses_same_fields_on_its_own_host(self):
        form = login_form(LOGIN, SERIES_LOGIN)
        self.assertEqual(form['url'], SERIES_LOGIN)
        self.assertEqual((form['username'], form['password']), ('email', 'pass'))

    def test_shared_valid_cookies_are_checked_on_series_host_without_post(self):
        with patch.object(self.client, 'fetch', return_value=(SERIES_LIST, SERIES_FAV)) as fetch:
            self.session.ensure('test@example.test', 'secret', site='series')
        fetch.assert_called_once_with(SERIES_FAV)
        self.assertTrue(self.session._authenticated)
        self.assertTrue(self.session._series_authenticated)

    def test_series_login_falls_back_to_own_form_when_film_session_does_not_apply(self):
        with patch.object(self.client, 'fetch', side_effect=[(LOGIN, SERIES_LOGIN), (LOGIN, SERIES_LOGIN),
                         ('signed in', bombuj.SERIES + '/'), (SERIES_LIST, SERIES_FAV)]) as fetch:
            self.session.ensure('test@example.test', 'secret', site='series')
        post = fetch.call_args_list[2]
        self.assertEqual(post.args, (SERIES_LOGIN,))
        self.assertTrue(post.kwargs['sensitive'])
        self.assertEqual(post.kwargs['data']['pass'], 'secret')
        self.assertEqual(fetch.call_args.args, (SERIES_FAV,))

    def test_film_login_does_not_authorize_unchecked_series_session(self):
        with patch.object(self.client, 'fetch') as fetch, self.assertRaises(SessionExpired):
            self.session.collection('series_history')
        fetch.assert_not_called()

    def test_lists_return_only_their_own_media_types_and_keep_pagination(self):
        self.session._series_authenticated = True
        for name, expected_url, kind in [('series_favourites', SERIES_FAV, 'tvshow'),
                                         ('series_history', HISTORY, 'episode')]:
            with self.subTest(name=name), patch.object(self.client, 'fetch', return_value=(SERIES_LIST, expected_url)) as fetch:
                entries, next_page = self.session.collection(name)
                fetch.assert_called_once_with(expected_url)
                self.assertEqual([entry['kind'] for entry in entries], [kind])
                self.assertEqual(next_page, expected_url + '?page=2')
                if kind == 'episode':
                    self.assertEqual((entries[0]['season'], entries[0]['episode']), (2, 5))

    def test_series_history_cannot_be_paginated_to_film_or_favourite_list(self):
        self.session._series_authenticated = True
        for url in (SERIES_FAV, COLLECTIONS['favourites'][1], bombuj.SERIES + '/prihlasit.php'):
            with self.subTest(url=url), self.assertRaises(LoginError):
                self.session.collection('series_history', url)

    def test_series_expiry_does_not_claim_film_session_expired(self):
        self.session._series_authenticated = True
        with patch.object(self.client, 'fetch', return_value=(LOGIN, SERIES_LOGIN)), self.assertRaises(SessionExpired):
            self.session.collection('series_history')
        self.assertTrue(self.session._authenticated)
        self.assertFalse(self.session._series_authenticated)

    def test_switching_account_clears_both_site_sessions(self):
        self.session._series_authenticated = True
        with patch.object(self.client, 'fetch', return_value=(LOGIN, SERIES_LOGIN)), self.assertRaises(LoginError):
            self.session.ensure('other@example.test', 'secret', site='series')
        self.assertFalse(self.session._authenticated)
        self.assertFalse(self.session._series_authenticated)

    def test_failed_series_login_preserves_existing_movie_identity_and_session(self):
        with patch.object(self.client, 'fetch', return_value=(LOGIN, SERIES_LOGIN)), self.assertRaises(LoginError):
            self.session.ensure('test@example.test', 'secret', site='series')
        self.assertTrue(self.session._authenticated)
        self.assertTrue(self.session.has_identity)
        self.assertFalse(self.session._series_authenticated)

    def test_sensitive_redirect_to_series_is_supported_and_remains_guarded(self):
        from urllib.request import Request
        handler = bombuj.SafeRedirectHandler()
        request = Request(SERIES_LOGIN, data=b'email=test&pass=secret')
        request._bombuj_credentials = True
        redirected = handler.redirect_request(request, None, 302, 'Found', {}, SERIES_FAV)
        self.assertTrue(redirected._bombuj_credentials)
        with self.assertRaises(bombuj.BombujError):
            handler.redirect_request(redirected, None, 302, 'Found', {}, 'https://other.example/')


class WebsiteWriteTests(unittest.TestCase):
    def test_supplied_get_endpoints_and_query_parameters_are_used_exactly_once(self):
        cases = [
            ('favourites', MOVIE, bombuj.FILMS + '/countOblubene.php', {'url': ['test-2026']}),
            ('watchlater', MOVIE, bombuj.FILMS + '/countPneskor.php', {'url': ['test-2026']}),
            ('series_favourites', SHOW, bombuj.SERIES + '/serial/countOblubene2.php', {'url': ['marshals-2026']}),
            ('series_history', EPISODE, bombuj.SERIES + '/serial/countPneskor2.php',
             {'url': ['marshals-2026'], 'seria': ['2'], 'epizoda': ['5']}),
        ]
        for collection, url, endpoint, args in cases:
            session = Session(bombuj.Client())
            with self.subTest(collection=collection), patch.object(session, '_collection_contains', side_effect=[False, True]) as contains, \
                    patch.object(session.client, 'fetch', return_value=('1', endpoint)) as fetch:
                self.assertTrue(session.add_to_collection(collection, url))
                fetch.assert_called_once()
                parts = urlsplit(fetch.call_args.args[0])
                self.assertEqual(parts.scheme + '://' + parts.netloc + parts.path, endpoint)
                self.assertEqual(parse_qs(parts.query), args)
                self.assertNotIn('data', fetch.call_args.kwargs)  # GET, as used by website.
                self.assertEqual(fetch.call_args.kwargs['referer'], url)
                self.assertEqual(contains.call_count, 2)  # Read before and verify after mutation.

    def test_existing_membership_never_sends_a_toggle(self):
        session = Session(bombuj.Client())
        with patch.object(session, '_collection_contains', return_value=True), patch.object(session.client, 'fetch') as fetch:
            self.assertFalse(session.add_to_collection('series_history', EPISODE))
        fetch.assert_not_called()

    def test_actual_paginated_membership_prevents_duplicate_write(self):
        session = Session(bombuj.Client())
        session._series_authenticated = True
        page2 = HISTORY + '?page=2'
        with patch.object(session.client, 'fetch', side_effect=[('<a href="?page=2">2</a>', HISTORY),
                          (SERIES_LIST, page2)]) as fetch:
            self.assertFalse(session.add_to_collection('series_history', EPISODE))
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [HISTORY, page2])

    def test_failed_or_expired_verification_never_repeats_the_write(self):
        for result in (False, SessionExpired('expired'), bombuj.BombujError('network error')):
            session = Session(bombuj.Client())
            with self.subTest(result=result), patch.object(session, '_collection_contains', side_effect=[False, result]), \
                    patch.object(session.client, 'fetch', return_value=('ok', bombuj.FILMS)) as fetch:
                with self.assertRaises(LoginError) as error:
                    session.add_to_collection('favourites', MOVIE)
                self.assertNotIsInstance(error.exception, SessionExpired)
                self.assertEqual(fetch.call_count, 1)

    def test_read_failure_stops_before_mutation(self):
        session = Session(bombuj.Client())
        with patch.object(session, '_collection_contains', side_effect=SessionExpired('expired')), \
                patch.object(session.client, 'fetch') as fetch, self.assertRaises(SessionExpired):
            session.add_to_collection('watchlater', MOVIE)
        fetch.assert_not_called()

    def test_mismatched_or_external_items_are_rejected_before_any_request(self):
        session = Session(bombuj.Client())
        for collection, url in [('favourites', SHOW), ('series_history', SHOW), ('series_favourites', EPISODE),
                                ('series_history', 'https://other.example/serial/test-1x2'), ('unknown', MOVIE)]:
            with self.subTest(collection=collection, url=url), patch.object(session.client, 'fetch') as fetch, self.assertRaises(LoginError):
                session.add_to_collection(collection, url)
            fetch.assert_not_called()

    def test_history_identity_normalises_episode_numbers(self):
        self.assertEqual(collection_item('series_history', bombuj.SERIES + '/serial/marshals-2026-02x05?tracking=1')[0], EPISODE)


class SeriesMenuTests(unittest.TestCase):
    setUpClass = classmethod(auth_tests.AccountMenuTests.setUpClass.__func__)
    setUp = auth_tests.AccountMenuTests.setUp
    queries = auth_tests.AccountMenuTests.queries

    def test_series_favourites_open_seasons_and_history_opens_episode_sources(self):
        for name, url, kind, action in [('series_favourites', SHOW, 'tvshow', 'seasons'),
                                      ('series_history', EPISODE, 'episode', 'sources')]:
            self.kodi['xbmcplugin'].reset_mock()
            self.app._account_checked.clear()
            entry = {'url': url, 'title': 'Marshals', 'kind': kind}
            with self.subTest(name=name), patch.object(self.app.session, 'ensure', return_value=True) as ensure, \
                    patch.object(self.app.session, 'collection', return_value=([entry], '')):
                self.app.account_list(name)
                ensure.assert_called_once_with('user@example.test', 'private password', force=False, site='series')
                self.assertEqual(self.queries()[0]['action'], [action])

    def test_series_login_failure_keeps_successful_movie_lists(self):
        def ensure(*args, **kwargs):
            if kwargs.get('site') == 'series':
                raise LoginError('Series login failed')
            return True
        with patch.object(self.app.session, 'ensure', side_effect=ensure):
            self.app.movies()
            self.app.series()
        self.assertEqual([q['collection'][0] for q in self.queries() if 'collection' in q], ['favourites', 'watchlater'])


class SeriesContextTests(unittest.TestCase):
    setUpClass = classmethod(list_tests.AccountContextMenuTests.setUpClass.__func__)
    setUp = list_tests.AccountContextMenuTests.setUp

    def test_series_and_episodes_offer_different_web_actions(self):
        for kind, url, name in [('tvshow', SHOW, 'series_favourites'), ('episode', EPISODE, 'series_history')]:
            with self.subTest(kind=kind):
                self.app.entry({'title': 'Marshals', 'url': url, 'kind': kind})
                contexts = [row for row in self.item.addContextMenuItems.call_args.args[0] if 'action=manage' not in row[1]]
                self.assertEqual(len(contexts), 1)
                self.assertEqual(contexts[0][0], 'Přidat do oblíbených' if kind == 'tvshow' else 'Označit jako zhlédnuté')
                query = parse_qs(urlsplit(contexts[0][1][len('RunPlugin('):-1]).query)
                self.assertEqual(query['collection'], [name])
                self.assertEqual(query['url'], [url])

    def test_history_action_checks_series_account_before_writing(self):
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure, \
                patch.object(self.app.session, 'add_to_collection', return_value=True) as add:
            self.app.account_add('series_history', EPISODE)
        ensure.assert_called_once_with('test@example.test', 'test-secret', force=False, site='series')
        add.assert_called_once_with('series_history', EPISODE)


if __name__ == '__main__':
    unittest.main()
