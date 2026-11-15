"""Empty account pages must not expose the website's background demo rows."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from resources.lib import bombuj
from resources.lib.auth import COLLECTIONS, LoginError, Session, SessionExpired
import test_auth as auth_tests


CASES = [
    ('favourites', 'filmy', bombuj.FILMS + '/online-film-example-2026', 'movie'),
    ('watchlater', 'filmy', bombuj.FILMS + '/online-film-example-2026', 'movie'),
    ('series_favourites', 'seriály', bombuj.SERIES + '/serial-example-2026', 'tvshow'),
    ('series_history', 'epizódy', bombuj.SERIES + '/serial/example-2026-2x5', 'episode'),
]


def demo_page(url, media, marker=None):
    message = marker if marker is not None else '<div class="empty"><font>Tento zoznam zatiaľ neobsahuje žiadne ' + media + '.</font></div>'
    return ('<div class="cbp-rfgrid"><a href="' + url + '">Background example</a>'
            '<a href="delete.php?id=123&amp;url=example-2026">Delete demo</a></div>'
            '<a href="?page=2">2</a>' + message)


class EmptyListTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(bombuj.Client())
        self.session._authenticated = True
        self.session._series_authenticated = True

    def test_all_four_empty_lists_ignore_demo_rows_and_pagination(self):
        for collection, media, url, _kind in CASES:
            endpoint = COLLECTIONS[collection][1]
            with self.subTest(collection=collection), patch.object(self.session.client, 'fetch', return_value=(demo_page(url, media), endpoint)):
                self.assertEqual(self.session.collection(collection), ([], ''))
                self.assertFalse(self.session._collection_contains(collection, url))

    def test_cached_empty_favourites_are_also_empty(self):
        for collection, media, url, _kind in (CASES[0], CASES[2]):
            attr = '_checked_page' if collection == 'favourites' else '_series_checked_page'
            setattr(self.session, attr, (demo_page(url, media), COLLECTIONS[collection][1]))
            with self.subTest(collection=collection), patch.object(self.session.client, 'fetch') as fetch:
                self.assertEqual(self.session.collection(collection), ([], ''))
            fetch.assert_not_called()

    def test_hidden_templates_and_script_strings_do_not_hide_real_items(self):
        collection, media, url, kind = CASES[1]
        message = 'Tento zoznam zatiaľ neobsahuje žiadne filmy.'
        markers = ['<div hidden>' + message + '</div>',
                   '<div style="display: none !important"><span>' + message + '</span></div>',
                   '<div style="visibility: hidden">' + message + '</div>',
                   '<div class="hidden">' + message + '</div>',
                   '<div aria-hidden="true">' + message + '</div>',
                   '<template><p>' + message + '</p></template>',
                   '<script>var emptyMessage = "' + message + '";</script>',
                   '<a href="' + url + '"><span>' + message + '</span></a>']
        for marker in markers:
            with self.subTest(marker=marker), patch.object(self.session.client, 'fetch', return_value=(demo_page(url, media, marker), COLLECTIONS[collection][1])):
                entries, next_page = self.session.collection(collection)
                self.assertEqual([(entry['url'], entry['kind']) for entry in entries], [(url, kind)])
                self.assertTrue(next_page.endswith('?page=2'))

    def test_nonempty_watchlater_list_still_returns_actual_movie(self):
        collection, media, url, kind = CASES[1]
        endpoint = COLLECTIONS[collection][1]
        with patch.object(self.session.client, 'fetch', return_value=(demo_page(url, media, ''), endpoint)):
            entries, _next = self.session.collection(collection)
        self.assertEqual([(entry['url'], entry['kind']) for entry in entries], [(url, kind)])
        self.assertIn('_delete_url', entries[0])

    def test_demo_delete_link_never_causes_a_mutation(self):
        collection, media, url, _kind = CASES[1]
        endpoint = COLLECTIONS[collection][1]
        with patch.object(self.session.client, 'fetch', return_value=(demo_page(url, media), endpoint)) as fetch:
            self.assertFalse(self.session.remove_from_collection(collection, url))
        fetch.assert_called_once_with(endpoint)

    def test_demo_rows_cannot_falsely_confirm_a_successful_add(self):
        collection, media, url, _kind = CASES[1]
        endpoint = COLLECTIONS[collection][1]
        with patch.object(self.session.client, 'fetch', side_effect=[(demo_page(url, media), endpoint),
                          ('ok', bombuj.FILMS + '/countPneskor.php'), (demo_page(url, media), endpoint)]) as fetch:
            with self.assertRaises(LoginError):
                self.session.add_to_collection(collection, url)
        self.assertEqual(fetch.call_count, 3)  # Read, one mutation, failed verification; no retries.

    def test_expired_login_is_checked_before_empty_state(self):
        collection, media, url, _kind = CASES[1]
        with patch.object(self.session.client, 'fetch', return_value=(demo_page(url, media), bombuj.FILMS + '/prihlasit.php')):
            with self.assertRaises(SessionExpired):
                self.session.collection(collection)


class EmptyListMenuTests(unittest.TestCase):
    setUpClass = classmethod(auth_tests.AccountMenuTests.setUpClass.__func__)
    setUp = auth_tests.AccountMenuTests.setUp

    def test_empty_web_list_shows_czech_notice_without_demo_items(self):
        self.app.session._series_authenticated = True
        collection, media, url, _kind = CASES[3]
        with patch.object(self.app.session, 'ensure', return_value=True), \
                patch.object(self.app.client, 'fetch', return_value=(demo_page(url, media), COLLECTIONS[collection][1])):
            self.app.run('action=account_list&collection=series_history')
        self.kodi['xbmcplugin'].addDirectoryItem.assert_not_called()
        message = self.kodi['xbmcgui'].Dialog.return_value.notification.call_args.args[1]
        self.assertEqual(message, 'Tento seznam na webu je prázdný')
        self.kodi['xbmcplugin'].endOfDirectory.assert_called_once_with(7, succeeded=True, cacheToDisc=False)


if __name__ == '__main__':
    unittest.main()
