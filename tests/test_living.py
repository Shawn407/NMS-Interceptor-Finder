"""No installed game is needed for stream safety and checkpoint tests."""
import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock,patch

from src.adapters.cli import Connection
from src.adapters.source import Source
from src.designer.living import LivingDesign
from src.search.living import Living,Task,_worlds,_shapes
from src.search.sites import requested_shapes,sites,STRICT,KINDS
from src.storage.library import Library


def site(key,rank='S'):
    cells=[[1,5],[1,6],[2,5],[2,6]]
    return dict(event='item',ordinal=2,shape='square',seed='0x'+key,siteSeed=key,lat=23.546,
                lon=-91.26,rank=rank,initial=cells,final=cells)


def events():
    tally=dict.fromkeys(KINDS,0)
    meta=dict(index=4,biome='Scorched',buildingLevel='Mid',dissonant=False)
    return [dict(event='started',kind='living',dimension=1,portal='402FC6BB4403',load='balanced',threads=2),
            dict(event='progress',scanned=0,total=2,planet=meta,counts=tally),
            site('E949EC24E7B5A487'),
            dict(event='done',scanned=2,total=2,planet=meta,counts=dict(tally,other=1,square=1))]


class Contract(unittest.TestCase):
    def test_five_shapes_and_no_trios(self):
        self.assertEqual(set(requested_shapes(list(STRICT))),{'T','I','L','Z','square'})
        self.assertEqual(requested_shapes([]),())
        self.assertEqual(_shapes('strict'),STRICT)
        self.assertEqual(_shapes('trio'),('trio',))
        for bad in [['trio'],['other'],['square','square'],None,True,'T',{},[[]]]:
            with self.assertRaises(ValueError):
                requested_shapes(bad)

    def stream(self,rows):
        pipe=Mock(stdin=BytesIO(),stdout=BytesIO(b''.join(
            json.dumps(dict(r,id='0')).encode()+b'\n' for r in rows)))
        client=Connection(None)
        self.addCleanup(client.close)
        return client._stream(pipe,dict(op='locate',kind='living',portal='402FC6BB4403',
                                        dimension=1,load='balanced',shapes=['square']),Event(),lambda r:None)

    def test_stream_keeps_sparse_ordinal_and_validates_filtered_count(self):
        self.assertEqual(self.stream(events())['scanned'],2)
        for i,change in [(0,dict(kind='sentinel')),(2,dict(ordinal=3)),(2,dict(shape='I')),
                         (3,dict(scanned=1)),(3,dict(counts=dict.fromkeys(KINDS,0)))]:
            feed=events()
            feed[i].update(change)
            with self.assertRaises(RuntimeError):
                self.stream(feed)
        feed=events()
        feed.pop(2)
        with self.assertRaises(RuntimeError):
            self.stream(feed)

    def test_independent_seed_rank_grid_and_world_proof(self):
        def query(feed):
            client=Mock()
            def receive(code,dim,fn,kind,shapes):
                for r in feed[:-1]:
                    fn(r)
                return feed[-1]
            client.locate.side_effect=receive
            return sites(client,'402FC6BB4403',1,kind='living',shapes=['square'])
        self.assertEqual(query(events())[0][0]['shape'],'square')
        for bad in [dict(shape='Z'),dict(seed='0x0000000000000000'),dict(rank='A'),
                    dict(final=[[1,1],[1,2],[1,3],[1,4]]),dict(lon=200)]:
            feed=events()
            feed[2].update(bad)
            with self.assertRaises(ValueError):
                query(feed)
        feed=events()
        feed[1]['planet']['biome']='Weird'
        with self.assertRaises(ValueError):
            query(feed)

    def test_systems_need_regular_buildings_not_dissonance(self):
        row=dict(address=(0,0,0,1),valid=True,inhabited=True,abandoned=False,uncharted=False,
                 planets=[dict(index=2,biome='Frozen',buildingLevel='Full',dissonant=False),
                          dict(index=1,biome='Dead',buildingLevel='Dead',dissonant=True)])
        self.assertEqual(_worlds(row),['200100000000'])
        for flag in ({'uncharted':True},{'abandoned':True},{'valid':False}):
            self.assertEqual(_worlds(dict(row,**flag)),[])

    def test_structure_before_paint_and_inactive_colour_never_credited(self):
        reader=Mock()
        doc=dict(selections=[dict(path='head',optionId='long')],colours={'BioShip_Cockpit':'4'},
                 rules={'head':'must','BioShip_Cockpit':'prefer'})
        def head(value):
            return dict(selections=[dict(path='head',optionId=value)])
        paint=dict(colours=doc['colours'],cockpitVisible=True)
        reader.batch.side_effect=[[head('short'),head('long'),head('long')],[dict(paint,cockpitVisible=False),paint]]
        batch=[dict(seed=s) for s in 'abc']
        app=LivingDesign(reader)
        chosen=list(app.filter(batch,doc,lambda:None))
        self.assertEqual(reader.batch.call_args_list[-1].args,('bioPaint',['b','c']))
        self.assertEqual([c['score'] for c in chosen],[0,1])
        doc['rules']['BioShip_Cockpit']='must'
        reader.batch.side_effect=[[head('long')],[dict(paint,cockpitVisible=False)]]
        self.assertFalse(list(app.filter(batch[:1],doc,lambda:None)))


class Checkpoint(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.app=Living(self.root,Source(),None)
        self.addCleanup(self.app.close)

    def test_offline_does_not_generate_fake_ship_or_storage(self):
        for action in ('bioSearch','bioLocate','bioLucky','bioInit'):
            with self.assertRaises(ValueError):
                self.app(dict(action=action))
        self.assertEqual(self.app(dict(action='bioList')),dict(blueprints=[],projects=[],favorites=[]))
        self.assertFalse(list(self.root.iterdir()))

    def test_different_sentinel_sites_survive_deduplication(self):
        lib=Library(self.root)
        hit=dict(build='a',environment='a',portal='portal',seed='seed')
        regular=lib.add(hit)
        a=lib.add(dict(hit,site={'siteSeed':'1'}))
        b=lib.add(dict(hit,site={'siteSeed':'2'}))
        self.assertEqual(len({regular,a,b}),3)
        self.assertEqual(lib.add(dict(hit,site={'siteSeed':'1'})),a)

    def test_volatile_draw_uses_a_random_member_of_matching_sites(self):
        task=Task(dict(elapsed=0,dimension=1,selected=['square'],systems=0,planets=0,
                       total=0,scanned=0,counts=dict.fromkeys(KINDS,0)),Mock())
        rows=[dict(address=(0,0,0,1),valid=True,inhabited=True,abandoned=False,uncharted=False,
                   planets=[dict(index=1,biome='Frozen',buildingLevel='Mid')])]
        done=events()[-1]
        with patch.object(self.app,'_regions',return_value=rows),patch.object(self.app.design,'resolve',side_effect=lambda x:x), \
             patch('src.search.living.sites',return_value=([site('1'),site('2')],done)), \
             patch('src.search.living.secrets.SystemRandom') as rng:
            rng.return_value.choice.side_effect=lambda seq:seq[-1]
            self.app._random(task)
            self.assertEqual(task.state['items'][0]['siteSeed'],'2')
            self.assertFalse(list(self.root.iterdir()))

    def test_untrusted_favorite_payload_and_interrupted_search(self):
        with self.assertRaises(ValueError):
            self.app(dict(action='bioFavorite',hit={'id':'forged'}))
        self.app.delivered['x']=dict(id='x',lat=10)
        self.app(dict(action='bioFavorite',hit=dict(id='x',lat=20)))
        self.assertEqual(self.app._list()['favorites'],[dict(id='x',lat=10)])
        self.app.store.save('project',dict(id='p',status='running',cursor=2,systems=8,addresses=19))
        self.assertEqual(self.app._saved('p')['status'],'paused')
        self.app(dict(action='bioCancel',id='p'))
        self.assertEqual(self.app._saved('p')['status'],'cancelled')
        self.assertEqual(self.app._saved('p')['cursor'],2)
        self.assertEqual([p.name for p in self.root.iterdir()],['living.sqlite'])
