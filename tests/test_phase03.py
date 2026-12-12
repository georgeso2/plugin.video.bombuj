import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from resources.lib import database as d
from resources.lib.bombuj import BombujError
from test_addon import MOVIE, EPISODE


class Storage(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = t.name
        self.old = Path(t.name, 'favourites.json')

    def test_upgrade(self):
        self.old.write_text(json.dumps([{'url': MOVIE+'?x=1'}, {'url': MOVIE}, {}]))
        db = d.Store(self.path)
        self.assertEqual(len(db.all()), 1)
        self.assertTrue(list(self.old.parent.glob('*.bak')))
        db.discard(MOVIE)
        self.assertFalse(d.Store(self.path).all())
        self.assertNotEqual(d.scope('a'), d.scope('b'))
        self.assertNotEqual(d.identify(EPISODE), d.identify(EPISODE+'1'))

    def test_failure(self):
        self.old.write_text('{')
        self.assertTrue(d.Store(self.path).warning)
        self.assertEqual(self.old.read_text(), '{')
        self.old.write_text(json.dumps([{'url':MOVIE}]))
        with patch.object(d.Store,'put',side_effect=BombujError()):
            self.assertFalse(d.Store(self.path).ready)
        db = d.Store(self.path)
        self.assertTrue(db.all())
        with self.assertRaises(RuntimeError), db.transaction() as c:
            db.remove('favourite', con=c)
            raise RuntimeError()
        self.assertTrue(db.all())
        with patch.object(d,'sqlite3',None):
            self.assertFalse(d.Store(self.path).ready)

    def test_concurrent(self):
        db = d.Store(self.path)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda i: d.Store(self.path).add({'url':MOVIE+str(i)}),range(8)))
        db.remove('cache')
        self.assertEqual(len(db.all()),8)
