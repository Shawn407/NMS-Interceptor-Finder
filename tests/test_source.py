from src.adapters.source import Source
import unittest


class Capabilities(unittest.TestCase):
    def test_unavailable(self):
        for source,status in [(Source(),'offline'),(Source(resources='r'),'resources'),
                              (Source(self,'r','other',True),'incompatible'),
                              (Source(self,'r','r',False),'unverified')]:
            self.assertEqual(source.info()['status'],status)
            with self.assertRaises(ValueError):
                source.base((0,0,0,1))

    name='合成测试'
    environment='test'
    version='1'

    def base(self,key):
        return dict(address=key,build='r',valid=False)

    domain='欧几里得 1–767'
    timeout=4
    def cancel(self): pass
    def confirm(self,key): raise AssertionError('无效星系无需复核')

    def test_incomplete(self):
        for name in ('base','confirm','domain','timeout','cancel'):
            with self.subTest(name=name):
                setattr(self,name,None)
                s=Source(self,'r','r',True)
                self.assertNotEqual(s.status,'ready')
                self.assertFalse(s.info()['modelReady'])
                with self.assertRaises(ValueError):
                    s.require()
                delattr(self,name)

    def test_provider(self):
        source=Source(self,'r','r',True)
        self.assertEqual(source.info()['status'],'ready')
        self.assertFalse(source.base((1,2,3,767))['valid'])
        with self.assertRaises(ValueError):
            source.base((1,2,3,768))
