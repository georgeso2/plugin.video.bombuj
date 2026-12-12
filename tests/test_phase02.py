import unittest
from unittest.mock import patch
import test_addon as f
from resources.lib import bombuj


class Stability(unittest.TestCase):
    setUpClass = classmethod(f.KodiFlowTests.setUpClass.__func__)
    setUp = f.KodiFlowTests.setUp
    last_query = f.KodiFlowTests.last_query

    def test_episode(self):
        with patch.object(self.client, 'fetch', return_value=('<a href="/serial/test-2x3">3</a>', f.SEASON)):
            self.app.episodes(f.SEASON, show='Test')
        with patch.object(self.client, 'fetch', return_value=(f.DETAIL + f.SOURCES, f.EPISODE)), patch.object(self.app, '_supports_host', return_value=True):
            self.app.run(self.last_query())
        with patch.object(self.client, 'fetch', return_value=('<video src="' + f.VIDEO + '"></video>', f.WRAPPER)), patch.object(self.app, '_hosted_factory', return_value=None):
            self.app.run(self.last_query())
        tag = self.item.getVideoInfoTag.return_value
        tag.setMediaType.assert_called_with('episode')
        tag.setTvShowTitle.assert_called_with('Test')
        tag.setEpisode.assert_called_with(3)
        tag.setSeason.assert_called_with(2)
        self.app.play(f.VIDEO, f.MOVIE)
        tag.setMediaType.assert_called_with('movie')

    def test_anonymous(self):
        self.addon.getSetting.side_effect = lambda k: 'true' if k == 'account_enabled' else ''
        with patch.object(self.app, 'ensure_account', side_effect=bombuj.BombujError()), patch.object(bombuj.Client, 'sources', return_value=([], {'title':'x'})):
            self.app.run('action=sources&url=' + f.MOVIE)
        self.assertIsNot(self.app.client, self.client)
        self.assertIsNone(self.app.client.cookie_path)

    def test_partial(self):
        error = bombuj.BombujError()
        for responses in [[error, ('<a href="/serial-test">Test</a>', f.SHOW)], [(f.CATALOGUE, f.MOVIE), error]]:
            with patch.object(self.client, 'fetch', side_effect=responses):
                self.assertEqual(len(self.client.search('a')), 1)
                self.assertTrue(self.client.search_errors)
        with patch.object(self.client, 'fetch', side_effect=error), self.assertRaises(bombuj.BombujError):
            self.client.search('b')

    def test_pagination(self):
        with patch.object(self.client, 'listing', return_value=([], f.SEASON + '&page=2')):
            self.app.episodes(f.SEASON, 'S2', show='Test')
        self.assertIn('show=Test', self.last_query())
        for val in ('', 'abc', '-2', '0', '9'*6000):
            rows, more = bombuj.parse_listing(f.CATALOGUE, bombuj.FILM_LIST.replace('page=1','page='+val))
            self.assertTrue(rows)
            self.assertFalse(more)
