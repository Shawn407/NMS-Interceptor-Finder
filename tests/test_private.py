import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from threading import Thread
from time import sleep
from src.adapters.private import Private


class Local(unittest.TestCase):
    def test_strict_encounter_version(self):
        from src.adapters.pool import Pool
        engine=Pool(Path('unused'),model=None).client('lookup')
        self.addCleanup(engine.close)
        self.assertTrue(engine.encounter_check)
        self.assertEqual(engine.version,'5b02525-readonly-3')

    def test_timeout_cancel(self):
        with TemporaryDirectory() as tmp:
            Path(tmp,'worker.py').write_text('import time;time.sleep(20)')
            engine=Private(Path(tmp),sys.executable)
            self.addCleanup(engine.close)
            engine.timeout=.2
            with self.assertRaises(TimeoutError):
                engine.request('hello')
            t=Thread(target=lambda: (sleep(.12),engine.cancel()))
            t.start()
            engine.timeout=4
            with self.assertRaises(InterruptedError):
                engine.request('hello')
            t.join()
            self.assertFalse(engine.process and engine.process.poll() is None)

    def test_no_fixture_channel(self):
        with TemporaryDirectory() as tmp:
            Path(tmp,'worker.py').write_text("import sys,json\nfor s in sys.stdin: print(json.dumps({'address':json.loads(s)['seed'],'fields':sorted(json.loads(s))}),flush=True)")
            engine=Private(Path(tmp),sys.executable)
            self.addCleanup(engine.close)
            got=engine.request('appearance',seed='0x1234')
            engine.close()
            self.assertEqual(got['fields'],['op','seed'])
            engine.close()
            self.assertEqual(got['address'],'0x1234')
