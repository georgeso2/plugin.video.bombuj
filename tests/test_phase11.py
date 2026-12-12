import tempfile
import json
import unittest
from unittest.mock import Mock
from resources.lib import library as lib, database
from test_addon import MOVIE


class Library(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as path:
            db=database.Store(path)
            item=dict(url=MOVIE+'?token=fixture',title='Film')
            key=lib.name_list(db,'Vidět')
            lib.toggle(db,key,item)
            lib.toggle(db,'later',item)
            lib.name_list(db,'Nový',key)
            raw=json.dumps(lib.snapshot(db,lib.GROUPS)).encode()
            self.assertNotIn(b'token',raw)
            lib.delete_list(db,key)
            self.assertFalse(db.rows('member'))
            rows=lib.decode(raw,lib.GROUPS)
            lib.merge(db,rows)
            lib.merge(db,rows)
            self.assertEqual(len(db.rows('member')),1)
            self.assertEqual(db.get('list',key)['name'],'Nový')
            for invalid in (b'{',b'{"version":2}',b'x'*(lib.LIMIT+1)):
                with self.assertRaises(ValueError):
                    lib.decode(invalid,lib.GROUPS)

    def test_transfer(self):
        write=Mock(side_effect=[True,lib.BombujError(),False])
        items=[dict(kind='movie',url=MOVIE,title='A')]*3
        self.assertFalse(lib.transfer(items,Mock(),write,lambda:True))
        self.assertEqual(len(lib.transfer(items,Mock(),write,lambda:False)),3)
        self.assertEqual(write.call_count,3)
