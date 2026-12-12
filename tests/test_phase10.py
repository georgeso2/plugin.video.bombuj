import tempfile
import unittest
from unittest.mock import Mock
from resources.lib import metadata as m, database
from test_addon import MOVIE, EPISODE


class Metadata(unittest.TestCase):
    def test_match(self):
        row=dict(title='Čaj',release_date='2020-02-02',id=1)
        self.assertEqual(m.match([row],'movie','čaj',2020),1)
        for group in ([row,dict(row,id=2)],[dict(row,media_type='tv')],[dict(row,release_date='2022')]):
            self.assertIsNone(m.match(group,'movie','čaj',2020))

    def test_optional(self):
        with tempfile.TemporaryDirectory() as path:
            db=database.Store(path)
            item=dict(kind='episode',url=EPISODE,season=2,episode=3,tmdb_id=1)
            fetch=Mock(side_effect=OSError())
            self.assertFalse(m.lookup(db,item,'',fetch))
            fetch.assert_not_called()
            self.assertFalse(m.lookup(db,item,'fixture',fetch))
            data=dict(id=4,name='abc',season_number=2,episode_number=3)
            fetch=Mock(side_effect=[data,dict(data,overview='example')])
            for i in range(2):
                result=m.lookup(db,item,'fixture',fetch)
                self.assertEqual(result['plot'],'example')
                self.assertFalse(result['poster'])
                self.assertFalse(result['trailer'])
            self.assertEqual(fetch.call_count,2)
            self.assertFalse(m.APPROVED)
