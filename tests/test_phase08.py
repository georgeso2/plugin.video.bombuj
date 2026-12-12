import tempfile
import unittest
from unittest.mock import Mock
from resources.lib import episodes as e, history, database
from test_addon import EPISODE


class Episodes(unittest.TestCase):
    def test_next(self):
        api=Mock()
        api.seasons.return_value=([{'season':2,'url':'a'},{'season':3,'url':'b'}],{})
        item={'url':EPISODE}
        next_item={'url':EPISODE[:-1]+'4'}
        api.listing.side_effect=[([item],'page2'),([next_item],'')]
        self.assertEqual(e.following(api,item,lambda:False),next_item)
        api.listing.side_effect=[([item],''),([{'url':EPISODE[:-3]+'3x1'}],'')]
        self.assertTrue(e.following(api,item,lambda:False))
        api.listing.side_effect=[([item,{'url':EPISODE[:-1]+'5'}],'')]
        self.assertIsNone(e.following(api,item,lambda:False))
        self.assertFalse(e.countdown(Mock(),5,'x',lambda:True,Mock()))

    def test_queue(self):
        with tempfile.TemporaryDirectory() as path:
            db=database.Store(path)
            a=database.scope('a')
            r=history.claim(db,history.ticket(db,dict(url=EPISODE),account=a))
            e.queue(db,r,'')
            e.queue(db,r,'other')
            self.assertFalse(db.rows('pending'))
            e.queue(db,r,a)
            e.queue(db,r,a)
            self.assertEqual(len(e.pending(db,a)),1)
            write=Mock(side_effect=e.BombujError())
            for _ in range(2):
                e.drain(db,a,Mock(),lambda:True,write)
            write.assert_called_once()
            self.assertTrue(e.pending(db,a)[0][1]['uncertain'])
            history.reset(db,dict(url=EPISODE))
            self.assertFalse(e.pending(db,a))
