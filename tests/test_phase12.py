import unittest
import test_addon as f


class Navigation(unittest.TestCase):
    setUpClass = classmethod(f.KodiFlowTests.setUpClass.__func__)
    setUp = f.KodiFlowTests.setUp

    def test_root(self):
        self.app.root()
        labels=[c.kwargs['label'] for c in self.kodi['xbmcgui'].ListItem.call_args_list]
        self.assertEqual(labels,['Pokračovat ve sledování','Hledat','Filmy','Seriály','Moje knihovna',
                                 'Můj účet','Nastavení','Diagnostika'])
        for action in ('movies','series','library','options','account','diagnostics','lists','recent','favourites','local'):
            self.player.reset_mock()
            self.app.run('action='+action)
            self.player.endOfDirectory.assert_called_once_with(7,succeeded=True,cacheToDisc=False)

    def test_local(self):
        self.app.entry(dict(title='Test',url=f.MOVIE,kind='movie'))
        self.assertIn('action=manage',str(self.item.addContextMenuItems.call_args))
        self.app.run('action=add_favourite&url='+f.MOVIE)
        self.assertEqual(len(self.app.db.all()),1)
