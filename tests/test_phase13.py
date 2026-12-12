import unittest
from unittest.mock import patch
import test_addon as f
from resources.lib import media,library,bombuj


class Diagnostics(unittest.TestCase):
    setUpClass = classmethod(f.KodiFlowTests.setUpClass.__func__)
    setUp = f.KodiFlowTests.setUp

    def test_summary(self):
        token='https://example.test/secret?token=hidden'
        self.kodi['xbmc'].getInfoLabel.return_value='21.1 '+token
        self.addon.getSetting.return_value=token
        self.app.db.ready=False
        self.kodi['xbmcaddon'].Addon.side_effect=RuntimeError(token)
        with patch.object(self.client,'fetch') as fetch:
            data=self.module.diagnostics.summary(self.app)
            self.assertNotIn('secret',str(data))
            self.assertNotIn('hidden',str(data))
            fetch.assert_not_called()

    def test_bad_routes(self):
        for url in ('https://example.test/',bombuj.FILMS+'/login/delete.php',bombuj.FILMS+'/countOblubene.php'):
            with self.assertRaises(ValueError):
                media.validate('play',dict(url=url))
        with self.assertRaises(bombuj.BombujError):
            library.local('../file')
