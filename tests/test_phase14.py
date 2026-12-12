import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import test_addon as f
from resources.lib import history, episodes, database, library
from resources.lib.bombuj import BombujError


class Upgrade(unittest.TestCase):
    def test_from_120(self):
        with tempfile.TemporaryDirectory() as path:
            root=Path(path)
            old=root/'favourites.json'
            old.write_text(json.dumps([{'url':f.EPISODE,'title':'S2'},{'url':f.MOVIE,'title':'Film'},
                                       {'url':f.SEASON,'title':'Série 2'}]),encoding='utf-8')
            files=[old,root/'settings.xml',root/'account.json',root/'cookies.txt']
            for file in files[1:]:
                file.write_bytes(b'{}')
            before=[file.read_bytes() for file in files]
            db=database.Store(path)
            self.assertEqual(len(database.Store(path).all()),3)
            self.assertEqual(before,[file.read_bytes() for file in files])
            self.assertEqual(len(library.snapshot(db,['favourite'])['records']),3)
            with db.transaction() as con:
                con.execute('PRAGMA user_version=9')
            self.assertFalse(database.Store(path).ready)
            self.assertEqual(len(db.all()),3)

    def test_unknown_profile(self):
        self.assertFalse(database.Store('special://profile').ready)
        with tempfile.TemporaryDirectory() as path:
            Path(path,'library.sqlite').write_bytes(b'invalid')
            self.assertFalse(database.Store(path).ready)
            self.assertEqual(Path(path,'library.sqlite').read_bytes(),b'invalid')

    def test_private_defaults(self):
        with tempfile.TemporaryDirectory() as path:
            db=database.Store(path)
            sid=history.ticket(db,dict(url=f.MOVIE,title='Film'),track=False,advance=False)
            self.assertNotIn(f.MOVIE,str(db.rows('session')))
            history.claim(db,sid)
            self.assertFalse(db.rows('generation'))
            with self.assertRaises(ValueError):
                db.add(dict(url=f.MOVIE,title='https://example.test/secret'))

    def test_scoped_queue(self):
        with tempfile.TemporaryDirectory() as path:
            db=database.Store(path)
            a=database.scope('a')
            r=history.claim(db,history.ticket(db,dict(url=f.EPISODE),account=a))
            episodes.queue(db,r,a)
            write=Mock()
            episodes.drain(db,a,Mock(side_effect=BombujError()),lambda:True,write)
            self.assertEqual(episodes.pending(db,a)[0][1]['tries'],1)
            with patch.object(episodes.time,'time',return_value=1e11):
                episodes.drain(db,a,Mock(),lambda:False,write)
                write.assert_not_called()
                episodes.drain(db,a,Mock(),lambda:True,write)
            write.assert_called_once()
            self.assertFalse(episodes.pending(db,a))


class Flow(unittest.TestCase):
    setUpClass = classmethod(f.KodiFlowTests.setUpClass.__func__)
    setUp = f.KodiFlowTests.setUp
    last_query = f.KodiFlowTests.last_query

    def test_auto(self):
        settings={'automatic':'true','history':'true','sub_mode':'Vypnuto'}
        self.addon.getSetting.side_effect=lambda k:settings.get(k,'')
        self.app.entry(dict(title='Test',kind='episode',url=f.EPISODE))
        query=self.last_query()
        self.assertIn('action=auto',query)
        with patch.object(self.client,'fetch',side_effect=[(f.SOURCES+f.DETAIL,f.EPISODE),
                          ('<video src="https://example.test/x.mp4"></video>',f.WRAPPER)]), \
                patch.object(self.app,'_supports_host',return_value=True),patch.object(self.app,'_hosted_factory',return_value=None):
            self.app.run(query)
        self.player.setResolvedUrl.assert_called_once_with(7,True,self.item)
        self.assertFalse(self.app.db.rows('progress'))
        key,rec=self.app.db.rows('session')[0]
        self.assertEqual(rec['key'],'episode:test:2:3')
        self.assertNotIn('example.test',str(rec))

    def test_find_and_forget(self):
        state={'remember_search':'true','username':'sample','account_enabled':'false'}
        self.addon.getSetting.side_effect=lambda k:state.get(k,'')
        self.addon.setSetting.side_effect=state.__setitem__
        with patch.object(self.client,'fetch',return_value=(f.CATALOGUE,f.MOVIE)):
            self.app.search('Čaj',scope='movie')
            self.app.find()
            self.assertIn('%C4%8Caj', self.player.addDirectoryItem.call_args_list[-2].args[1])
        self.kodi['xbmcgui'].Dialog.return_value.yesno.return_value=True
        self.app.forget()
        self.assertEqual(state['username'],'')
        self.assertEqual(state['password'],'')
        self.assertTrue(self.app.db.rows('search'))

    def test_filters_with_state(self):
        dialog=self.kodi['xbmcgui'].Dialog.return_value
        dialog.select.side_effect=[0,0,0,0]
        dialog.multiselect.return_value=[]
        with patch.object(self.app.catalog,'genres',return_value=[{'title':'A'}]), patch.object(
                self.app.catalog,'listing',return_value=([dict(url=f.MOVIE,title='A',kind='movie')],f.bombuj.FILM_LIST.replace('page=1','page=2'))):
            self.app.run('action=advanced')
            next_url=self.player.addDirectoryItem.call_args_list[-2].args[1]
            self.assertIn('state=',next_url)
            self.app.run(next_url.split('?')[1])
            self.assertEqual(dialog.select.call_count,4)

    def test_old_tags(self):
        self.item.getVideoInfoTag.side_effect=AttributeError()
        self.app._info(self.item,dict(kind='episode',show='S',episode=3,title='E'))
        self.assertEqual(self.item.setInfo.call_args.args[1]['tvshowtitle'],'S')

    def test_skip_missing_capability(self):
        self.kodi['xbmc'].Player.return_value=object()
        self.app.play(f.VIDEO, f.MOVIE)
        self.player.setResolvedUrl.assert_called_once_with(7,True,self.item)
        self.assertFalse(self.app.db.rows('session'))
