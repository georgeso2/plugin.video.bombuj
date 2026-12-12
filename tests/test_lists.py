"""Context-menu and account-list write regressions."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib import bombuj
from resources.lib.auth import COLLECTIONS, LoginError, Session, SessionExpired, movie_url


MOVIE = bombuj.FILMS + '/online-film-test-2026'


class CollectionMembershipTests(unittest.TestCase):
    def test_movie_identity_strips_tracking_parameters_and_normalises_site_alias(self):
        self.assertEqual(movie_url('https://bombuj.si/online-film-test-2026?tracking=1#player'), MOVIE)
        for url in ('https://other.example/online-film-test-2026', bombuj.SERIES + '/serial-test',
                    'http://www.bombuj.si/online-film-test-2026'):
            with self.subTest(url=url), self.assertRaises(LoginError):
                movie_url(url)

    def test_membership_check_includes_paginated_results_and_does_not_use_stale_cache(self):
        session = Session(bombuj.Client())
        session._checked_page = ('old content', COLLECTIONS['favourites'][1])
        second_page = COLLECTIONS['favourites'][1] + '?page=2'
        with patch.object(session, 'collection', side_effect=[([], second_page),
                                 ([{'url': MOVIE, 'kind': 'movie'}], '')]) as fetch:
            self.assertTrue(session._collection_contains('favourites', MOVIE))
        self.assertIsNone(session._checked_page)
        self.assertEqual(fetch.call_args.args, ('favourites', second_page))

    def test_pagination_cycle_is_an_error_instead_of_permission_to_write(self):
        session = Session(bombuj.Client())
        with patch.object(session, 'collection', return_value=([], COLLECTIONS['favourites'][1])):
            with self.assertRaisesRegex(LoginError, 'projít'):
                session._collection_contains('favourites', MOVIE)


class AccountContextMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kodi = {name: MagicMock() for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}
        with patch.dict(sys.modules, cls.kodi):
            spec = importlib.util.spec_from_file_location('bombuj_lists_main_test', ROOT / 'main.py')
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
        self.settings = {'account_enabled': 'true', 'username': 'test@example.test', 'password': 'test-secret'}
        self.addon.getSetting.side_effect = lambda key: self.settings.get(key, 'false')
        self.app = self.module.App('plugin://plugin.video.bombuj/', 7, self.addon, bombuj.Client(self.temp.name))
        self.item = self.kodi['xbmcgui'].ListItem.return_value

    def test_movie_offers_only_two_short_web_actions_for_enabled_account(self):
        self.app.entry({'title': 'Test', 'url': MOVIE, 'kind': 'movie'})
        contexts = [row for row in self.item.addContextMenuItems.call_args.args[0] if 'action=manage' not in row[1]]
        self.assertEqual([title for title, _command in contexts], ['Přidat do oblíbených', 'Zhlédnout později'])
        queries = [parse_qs(urlsplit(command[len('RunPlugin('):-1]).query) for _title, command in contexts]
        self.assertEqual([query['collection'][0] for query in queries], ['favourites', 'watchlater'])
        self.assertTrue(all(query['action'] == ['account_add'] and query['url'] == [MOVIE] for query in queries))
        self.assertNotIn('test-secret', str(contexts))

    def test_unsupported_items_and_disabled_account_have_no_web_write_actions(self):
        for kind, enabled in (('season', 'true'), ('movie', 'false'), ('episode', 'false')):
            with self.subTest(kind=kind, enabled=enabled):
                self.settings['account_enabled'] = enabled
                self.app.entry({'title': 'Test', 'url': MOVIE, 'kind': kind})
                contexts = [row for row in self.item.addContextMenuItems.call_args.args[0] if 'action=manage' not in row[1]]
                self.assertEqual(len(contexts), 0 if enabled == 'true' else 1)
                if contexts:
                    self.assertIn('action=add_favourite', contexts[0][1])

    def test_selected_context_action_logs_in_and_only_writes_selected_list(self):
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure, \
                patch.object(self.app.session, 'add_to_collection', return_value=True) as add:
            self.app.run('action=account_add&collection=watchlater&url=' + MOVIE)
        ensure.assert_called_once_with('test@example.test', 'test-secret', force=False)
        add.assert_called_once_with('watchlater', MOVIE)
        self.kodi['xbmc'].executebuiltin.assert_called_once_with('Container.Refresh')
        message = self.kodi['xbmcgui'].Dialog.return_value.notification.call_args.args[1]
        self.assertIn('Přidáno do seznamu', message)
        self.kodi['xbmcplugin'].endOfDirectory.assert_not_called()

    def test_already_present_is_not_reported_as_a_new_write(self):
        with patch.object(self.app.session, 'ensure', return_value=True), \
                patch.object(self.app.session, 'add_to_collection', return_value=False):
            self.app.run('action=account_add&collection=favourites&url=' + MOVIE)
        message = self.kodi['xbmcgui'].Dialog.return_value.notification.call_args.args[1]
        self.assertIn('již je v seznamu', message)

    def test_failed_login_does_not_attempt_a_write(self):
        with patch.object(self.app.session, 'ensure', side_effect=LoginError('Failed')), \
                patch.object(self.app.session, 'add_to_collection') as add:
            self.app.run('action=account_add&collection=favourites&url=' + MOVIE)
        add.assert_not_called()
        self.kodi['xbmc'].executebuiltin.assert_not_called()
        self.kodi['xbmcplugin'].endOfDirectory.assert_not_called()

    def test_expired_session_retries_once_after_login(self):
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure, \
                patch.object(self.app.session, 'add_to_collection', side_effect=[SessionExpired('Expired'), True]) as add:
            self.app.run('action=account_add&collection=favourites&url=' + MOVIE)
        self.assertEqual(ensure.call_count, 2)
        self.assertTrue(ensure.call_args.kwargs['force'])
        self.assertEqual(add.call_count, 2)

    def test_unknown_collection_cannot_trigger_login_or_write(self):
        with patch.object(self.app.session, 'ensure') as ensure, \
                patch.object(self.app.session, 'add_to_collection') as add:
            self.app.run('action=account_add&collection=unknown&url=' + MOVIE)
        ensure.assert_not_called()
        add.assert_not_called()


if __name__ == '__main__':
    unittest.main()
