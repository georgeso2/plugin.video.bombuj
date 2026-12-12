import importlib
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from resources.lib import history as h
from resources.lib.database import Store
from test_addon import EPISODE, MOVIE


class Lifecycle(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Store(folder.name)
        self.item = dict(url=EPISODE,title='test')

    def test_positions(self):
        sid = h.ticket(self.db,self.item)
        r = h.claim(self.db,sid)
        self.assertIsNone(h.claim(self.db,sid))
        self.assertIsNone(h.claim(self.db,'unrelated'))
        self.assertFalse(h.save(self.db,r,10,0,90))
        self.assertFalse(h.save(self.db,r,40,100,90))
        new = h.claim(self.db,h.ticket(self.db,self.item))
        self.assertEqual(h.resume(new,100),40)
        self.assertIsNone(h.resume(new,120))
        self.assertIsNone(h.resume(dict(new,start=True),100))
        self.assertFalse(h.save(self.db,r,95,100,90))
        self.assertFalse(h.save(self.db,new,90,100,90,error=True))
        self.assertTrue(h.save(self.db,new,90,100,90))
        h.reset(self.db,self.item)
        self.assertFalse(h.save(self.db,new,100,100,90))
        self.assertFalse(self.db.rows('progress'))

    def test_kodi(self):
        kodi = {key:MagicMock() for key in ('xbmc','xbmcaddon','xbmcvfs','xbmcgui')}
        kodi['xbmc'].Player = object
        kodi['xbmcvfs'].translatePath.return_value = str(self.db.path[:-15])
        with patch.dict(sys.modules,kodi):
            svc = importlib.import_module('service')
            svc.run()
            player = svc.Player(self.db,MagicMock(),MagicMock())
            player.monitor.abortRequested.return_value=False
            player.addon.getSetting.side_effect=lambda k:'true' if k=='history' else ''
            player.current=lambda:h_id
            h_id='foreign'
            player.onAVStarted()
            self.assertIsNone(player.active)
            h_id=h.ticket(self.db,dict(url=MOVIE),track=True)
            player.getTime=lambda:99
            player.getTotalTime=lambda:100
            player.completed=MagicMock()
            player.onAVStarted()
            player.onPlayBackPaused()
            player.onPlayBackEnded()
            player.onPlayBackEnded()
            player.completed.assert_called_once()
