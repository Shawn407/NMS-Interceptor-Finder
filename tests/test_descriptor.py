"""Small constructed byte buffers, never read an installed game."""
import struct
import unittest
from src.adapters.descriptor import descriptor
from src.core.catalogue import expand


def tree(ref=b''):
    buf=bytearray(360)
    struct.pack_into('<I',buf,12,99)
    struct.pack_into('<qi',buf,32,16,1)
    struct.pack_into('<qi',buf,48,32,1)
    buf[64:68]=b'root'
    buf[80:83]=b'one'
    if ref:
        struct.pack_into('<qi',buf,128,160,1)
        struct.pack_into('<qi',buf,288,16,len(ref))
        buf[304:304+len(ref)]=ref
    return buf


class Descriptor(unittest.TestCase):
    def test_reference(self):
        root=descriptor(tree(b'link'),99,{'link':tree()})
        self.assertEqual([r['path'] for r in expand(root)],['root','root/one/root'])

    def test_corrupt(self):
        bad=tree()
        struct.pack_into('<i',bad,40,-1)
        for buf in (b'',tree()[:125],bad,tree(b'unknown'),tree(b'loop')):
            with self.assertRaises(ValueError):
                descriptor(buf,99,{'loop':tree(b'loop')})
        with self.assertRaises(ValueError):
            descriptor(tree(),12,{})

    def test_workshop_roundtrip(self):
        from src.designer.workshop import Workshop
        from src.core.design import blank
        rows=expand(descriptor(tree(b'link'),99,{'link':tree()}))
        app=Workshop(rows=rows,build='synthetic')
        d=blank()
        for r in rows:
            self.assertEqual(r['name'],r['id'])
            d=app(dict(action='choose',path=r['path'],value='one',doc=d))['doc']
        locks=app(dict(action='exact',doc=d))['locks']
        self.assertEqual(locks,['part:root=one','part:root/one/root=one'])
        d['filter']['must']=locks
        back=app(dict(action='check',doc=app(dict(action='export',doc=d))))
        self.assertFalse(back['errors']+back['invalid'])
        self.assertEqual(back['doc'],d)

    def test_cycle(self):
        buf=tree()
        struct.pack_into('<qi',buf,112,176,1)
        struct.pack_into('<qI',buf,288,-256,99)
        with self.assertRaises(ValueError):
            descriptor(buf,99,{})
