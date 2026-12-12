import unittest
from unittest.mock import Mock
from resources.lib import subtitles as s, playback


class Preferences(unittest.TestCase):
    def test_skip(self):
        client=Mock()
        player=playback.Resolver(client)
        player.subs=False
        client.media_headers.return_value={}
        player.resolve('https://example.test/x.mp4')
        client.fetch_resource.assert_not_called()
        cache=s.SubtitleCache(client,'.')
        cache.skip=lambda:True
        cache.deadline=1e15
        with self.assertRaises(ValueError):
            cache._get('x','',{})

    def test_tracks(self):
        rows=[{'language':x} for x in ('','en','cs','sk')]
        self.assertEqual(s.preferred(rows,['sk','cs']),rows[:1:-1])
        addon,player=Mock(),Mock()
        addon.getSetting.side_effect=lambda k:{'sub_foreign':'true','sub1':'cs'}.get(k)
        player.getAvailableSubtitleStreams.return_value=['en','ces']
        s.select_track(player,addon,'')
        player.showSubtitles.assert_not_called()
        s.select_track(player,addon,'en')
        player.setSubtitleStream.assert_called_once_with(1)
