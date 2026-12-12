"""Delete only through the current authenticated list's own item links."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib import bombuj
from resources.lib.auth import COLLECTIONS, LoginError, Session, SessionExpired, deletion_links
import test_lists as list_tests

LATER = COLLECTIONS['watchlater'][1]
MOVIE = bombuj.FILMS + '/online-film-v-srdci-divociny-2026'
DELETE = LATER + 'delete.php?id=485311&url=v-srdci-divociny-2026'
LIST = '''<div class="cbp-rfgrid"><a href="/online-film-v-srdci-divociny-2026">V srdci divociny</a>
<a href="delete.php?id=485311&amp;url=v-srdci-divociny-2026">Odstrániť</a></div>'''


class RemovalTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(bombuj.Client())
        self.session._authenticated = True

    def test_list_associates_delete_link_with_matching_movie_only(self):
        html = LIST.replace('</div>', '<a href="/online-film-other-2026">Other</a></div>')
        with patch.object(self.session.client, 'fetch', return_value=(html, LATER)):
            entries, _next = self.session.collection('watchlater')
        self.assertEqual(entries[0]['_delete_url'], DELETE)
        self.assertEqual(entries[0]['account_collection'], 'watchlater')
        self.assertNotIn('_delete_url', entries[1])

    def test_delete_fetches_current_id_and_verifies_absence(self):
        new_delete = DELETE.replace('485311', '987654')
        with patch.object(self.session.client, 'fetch', side_effect=[(LIST.replace('485311', '987654'), LATER),
                        ('removed', LATER), ('<p>Empty</p>', LATER)]) as fetch:
            self.assertTrue(self.session.remove_from_collection('watchlater', MOVIE))
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [LATER, new_delete, LATER])
        self.assertTrue(fetch.call_args_list[1].kwargs['sensitive'])
        self.assertNotIn('data', fetch.call_args_list[1].kwargs)

    def test_absent_item_requires_no_mutation(self):
        with patch.object(self.session.client, 'fetch', return_value=('<p>Empty</p>', LATER)) as fetch:
            self.assertFalse(self.session.remove_from_collection('watchlater', MOVIE))
        fetch.assert_called_once_with(LATER)

    def test_unrecognised_delete_link_does_not_guess_an_endpoint_or_id(self):
        html = '<a href="' + MOVIE + '">Movie</a>'
        with patch.object(self.session.client, 'fetch', return_value=(html, LATER)) as fetch, self.assertRaises(LoginError):
            self.session.remove_from_collection('watchlater', MOVIE)
        fetch.assert_called_once_with(LATER)

    def test_unconfirmed_deletion_is_never_retried(self):
        for after in [(LIST, LATER), ('<form method="post"><input type="password" name="pass"></form>',
                                     bombuj.FILMS + '/prihlasit.php'), bombuj.BombujError('connection lost')]:
            self.session._authenticated = True
            with self.subTest(after=after), patch.object(self.session.client, 'fetch', side_effect=[(LIST, LATER),
                             ('ok', LATER), after]) as fetch:
                with self.assertRaises(LoginError) as error:
                    self.session.remove_from_collection('watchlater', MOVIE)
                self.assertNotIsInstance(error.exception, SessionExpired)
                self.assertEqual([call.args[0] for call in fetch.call_args_list].count(DELETE), 1)

    def test_only_exact_same_list_https_delete_urls_and_unambiguous_ids_are_allowed(self):
        bad_urls = [DELETE.replace('www.bombuj.si', 'other.example'), DELETE.replace('https:', 'http:'),
                    DELETE.replace('/pozriet-neskor/', '/oblubene/'), DELETE.replace('485311', 'oops'),
                    DELETE + '&id=999', DELETE + '&redirect=https://other.example/']
        for url in bad_urls:
            with self.subTest(url=url):
                self.assertEqual(deletion_links('<a href="' + url + '">Delete</a>', LATER, 'watchlater'), {})

    def test_series_delete_links_are_discovered_in_their_own_list_only(self):
        fav = COLLECTIONS['series_favourites'][1]
        url = fav + 'delete.php?id=123&url=marshals-2026'
        links = deletion_links('<a href="' + url + '">Delete</a>', fav, 'series_favourites')
        self.assertEqual(links, {bombuj.SERIES + '/serial-marshals-2026': url})
        history = COLLECTIONS['series_history'][1]
        url = history + 'delete.php?id=456&url=marshals-2026&seria=2&epizoda=5'
        links = deletion_links('<a href="' + url + '">Delete</a>', history, 'series_history')
        self.assertEqual(links, {bombuj.SERIES + '/serial/marshals-2026-2x5': url})


class RemovalMenuTests(unittest.TestCase):
    setUpClass = classmethod(list_tests.AccountContextMenuTests.setUpClass.__func__)
    setUp = list_tests.AccountContextMenuTests.setUp

    def test_only_the_opened_list_gets_a_remove_action_and_numeric_id_is_not_in_plugin_url(self):
        entry = {'title': 'Movie', 'url': MOVIE, 'kind': 'movie', '_delete_url': DELETE, 'account_collection': 'watchlater'}
        self.app.entry(entry)
        contexts = [row for row in self.item.addContextMenuItems.call_args.args[0] if 'action=manage' not in row[1]]
        self.assertEqual([title for title, _command in contexts], ['Přidat do oblíbených', 'Odebrat ze seznamu'])
        query = parse_qs(urlsplit(contexts[-1][1][len('RunPlugin('):-1]).query)
        self.assertEqual(query['action'], ['account_remove'])
        self.assertEqual(query['collection'], ['watchlater'])
        self.assertNotIn('485311', str(contexts))

    def test_removal_route_refreshes_directory_without_endofdirectory(self):
        with patch.object(self.app.session, 'ensure', return_value=True), \
                patch.object(self.app.session, 'remove_from_collection', return_value=True) as remove:
            self.app.run('action=account_remove&collection=watchlater&url=' + MOVIE)
        remove.assert_called_once_with('watchlater', MOVIE)
        self.kodi['xbmc'].executebuiltin.assert_called_once_with('Container.Refresh')
        self.kodi['xbmcplugin'].endOfDirectory.assert_not_called()

    def test_uncertain_write_error_does_not_reauthenticate_and_repeat_deletion(self):
        with patch.object(self.app.session, 'ensure', return_value=True) as ensure, \
                patch.object(self.app.session, 'remove_from_collection', side_effect=LoginError('Cannot verify')) as remove:
            self.app.run('action=account_remove&collection=watchlater&url=' + MOVIE)
        self.assertEqual(ensure.call_count, 1)
        self.assertEqual(remove.call_count, 1)


if __name__ == '__main__':
    unittest.main()
