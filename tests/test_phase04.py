import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock
from resources.lib import catalog, database, bombuj
import test_addon as f


class Cache(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.db = database.Store(t.name)
        self.client = bombuj.Client()
        self.now = 1
        self.c = catalog.Catalog(self.client, self.db, clock=lambda:self.now)

    def test_expiry(self):
        url = bombuj.FILM_LIST
        with patch.object(self.client,'fetch',return_value=(f.CATALOGUE,url)) as fetch:
            start = time.perf_counter()
            self.c.listing(url)
            cold = time.perf_counter()
            self.c.listing(url)
            print('fixture cold/warm ms',round(1000*(cold-start),3),round(1000*(time.perf_counter()-cold),3))
            self.assertEqual(fetch.call_count,1)
            self.now += 900
            self.c.listing(url)
            self.assertEqual(fetch.call_count,2)
            self.c.filters = 'x'
            with patch.object(catalog,'MAX_ROWS',1):
                self.c.listing(url)
            self.assertEqual(fetch.call_count,3)
            self.assertEqual(self.c.stats()[0],1)
            self.db.remove('cache')
            self.assertFalse(self.c.stats()[0])

    def test_safety(self):
        self.assertFalse(catalog.public([f.VIDEO]))
        self.c.cancel = lambda: True
        with self.assertRaises(bombuj.BombujError):
            self.c.listing(f.MOVIE)
        with self.assertRaises(bombuj.BombujError):
            bombuj.parse_listing(f.CATALOGUE, f.MOVIE, section='gone')
        with patch.object(self.client.opener,'open') as op:
            op.return_value.__enter__.return_value.read.return_value = b'x'*4194305
            with self.assertRaises(bombuj.BombujError):
                self.client.fetch(f.MOVIE)
