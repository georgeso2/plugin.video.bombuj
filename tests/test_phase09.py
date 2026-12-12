import tempfile
import unittest
from resources.lib import filters as f, database, bombuj
from test_addon import CATALOGUE


class Search(unittest.TestCase):
    def test_log(self):
        with tempfile.TemporaryDirectory() as path:
            db=database.Store(path)
            for i in range(32):
                f.remember(db,str(i),'all')
            for q in ('Čaj','čaj'):
                f.remember(db,q,'movie')
            self.assertEqual(len(db.rows('search')),30)
            self.assertEqual(db.rows('search')[0][1]['query'],'čaj')
            db.remove('search')
            self.assertFalse(db.rows('search'))

    def test_filters(self):
        row=bombuj.parse_listing(CATALOGUE,bombuj.FILM_LIST)[0][0]
        self.assertEqual(f.refine([row,row,{'url':'x'}],'2026',85),[row])
        self.assertFalse(f.refine([row],'2026',86))
        self.assertFalse(f.refine([row],language='Titulky'))
