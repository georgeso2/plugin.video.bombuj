import unittest
from unittest.mock import Mock
from resources.lib import choices as c


class Choices(unittest.TestCase):
    def test_order(self):
        a,b,d = [dict(title=x,language='',url='https://a.example/') for x in ('a','720p','4K')]
        self.assertEqual(c.rank([a,b,d], {}, {}),[a,b,d])
        self.assertEqual(c.rank([a,b,d], {'maximum':'1080','quality':'720'}, {}),[b,a])
        self.assertFalse(c.audio('EN + tit'))
        b['url']='https://b.example/'
        self.assertEqual(c.rank([a,b],{'last_host':'true'},{'b.example':{'success':22}}),[b,a])

    def test_retry(self):
        resolve = Mock(side_effect=c.Transient())
        with self.assertRaises(c.Transient):
            c.attempt([1]*5,resolve,lambda:False,True)
        self.assertEqual(resolve.call_count,3)
        resolve=Mock(side_effect=c.BombujError())
        with self.assertRaises(c.BombujError):
            c.attempt([1]*4,resolve,lambda:False,True)
        c.attempt([1]*4,resolve,lambda:True,True)
        self.assertEqual(resolve.call_count,1)
