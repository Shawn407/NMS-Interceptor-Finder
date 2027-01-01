"""Opt-in, end-to-end benchmark with temporary SQLite projects and the checked CLI."""
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from unittest.mock import patch

from src import main
from tests.live import require_live, _close, optional_cli

# Stage 3A's entire ordered structural shortlist, before its old geometry filter.
EXPECTED = [
    ('214F43EF33D6', '0xD5E6682C5FF08FA8'), ('611343EF43D6', '0xA92BB980C2DA4EE3'),
    ('10A843EF43D6', '0x6C729B3A04BD1FE0'), ('305844EF33D6', '0x5F04131880E5C41C'),
    ('21A344EF43D6', '0xCB3C95950E5EADC8'), ('40D845EF33D6', '0xE7F80A7ACD20E6C9'),
    ('21C545EF43D6', '0xD866FE436D7C2FBE'), ('404645EF53D6', '0x814D03559445F3C0'),
    ('302C43EF33D7', '0x726306D78527C48D'), ('321543EF43D7', '0xEB1A6D597113C587'),
    ('40F343EF43D7', '0xABC037AD81B37791'), ('119844EF33D7', '0x90B3F8FD8A006A1B'),
]


def _measure(d, process, baseline, mode):
    import psutil
    path = Path(main.__file__).resolve().parents[1]/'examples/compact-basic.json'
    doc = d.checked(json.loads(path.read_bytes()))
    full = mode == 'all'
    if full:
        doc['filter'].update(must=[], absentGroups=[], exclude=[], prefer=[], paint=[])
    key = d.store.create(doc, seed=20270101)['id']
    provider = d.jobs.source.provider
    link = provider.pool.connection
    model = provider.pool.model
    timings, calls, amounts = Counter(), Counter(), Counter()
    spans = []
    def wrap(obj, name):
        original = getattr(obj,name)
        def call(*args, **kwargs):
            label = args[0] if name=='batch' else name
            if name=='batch':
                amounts[label] += len(args[1])
            if name=='_stream' and args[1]['op']=='scan-sentinel':
                args[1]['profile'] = True
            t = perf_counter()
            result = original(*args,**kwargs)
            end = perf_counter()
            timings[label] += end-t
            calls[label] += 1
            if name=='_stream':
                spans.append((t,end))
                if 'profile' in result:
                    totals = result['profile']
                    timings['native'] += result['elapsedMs']/1000
                    timings['handOff'] += totals['settlementMs']/1000
                    amounts['regions'] += totals['regions']
                    amounts['cached'] += totals['regionCacheHits']
                    amounts['eligible'] += result['counts']['eligible']
            return result
        return call

    peak = private = refreshed = 0
    with ExitStack() as stack:
        for obj, name in ((link,'_stream'),(model,'batch'),(provider,'candidates'),(d.store,'save')):
            stack.enter_context(patch.object(obj,name,wrap(obj,name)))
        stack.enter_context(patch.object(model,'mesh',side_effect=AssertionError('unexpected geometry')))
        start = perf_counter()
        d.jobs.start(key, doc)
        while d.jobs.status(key)['status'] == 'running':
            if perf_counter()-refreshed >= .5:
                family = (set(process.children(recursive=True)) - baseline) | {process}
                refreshed = perf_counter()
            memory = []
            for p in family:
                try:
                    memory.append(p.memory_info())
                except psutil.NoSuchProcess:
                    pass
            peak = max(peak, sum(m.rss for m in memory))
            private = max(private, sum(getattr(m,'private',0) for m in memory))
            assert perf_counter()-start < 180
            sleep(.01)
        elapsed = perf_counter()-start
    row = d.store.get(key)
    hits = [(h['portal'],h['seed']) for h in row['hits']]
    assert row['job']['status']=='done',row['job']
    expected = 524 if full else len(EXPECTED)
    assert row['stats']==dict(done=10000,valid=6162,hits=expected), row['stats']
    assert amounts['eligible']==amounts['structure']==524 and amounts['paint']==expected,amounts
    assert len(hits)==100 if full else hits==EXPECTED, hits
    assert all('jetCount' not in h and h['selections'] and h['colours'] for h in row['hits'])
    timings['gaps'] = sum(b[0]-a[1] for a,b in zip(spans,spans[1:]))
    timings['tail'] = start+elapsed-spans[-1][1]
    report = dict(mode=mode,elapsed=round(elapsed,4), speed=round(10000/elapsed,2),
                  ratio=round(54.60/elapsed,2),rssMiB=round(peak/2**20,1),
                  privateMiB=round(private/2**20,1),stats=row['stats'],amounts=dict(amounts),
                  calls=dict(calls),times={k:round(v,4) for k,v in timings.items()})
    print(json.dumps(report),flush=True)
    return report


def benchmark():
    import psutil
    process = psutil.Process()
    baseline = set(process.children(recursive=True))
    before = perf_counter()
    src = require_live()
    try:
        with TemporaryDirectory() as data, main.serve(lambda _: None, data, src) as server:
            d = server.dispatch
            print('Application resource preparation (s)',round(perf_counter()-before,3))
            link = d.jobs.source.provider.pool.connection
            assert link.child is None and link.mode=='balanced'
            reports = [_measure(d,process,baseline,'cold')]
            engine = link.child
            for mode in ('warm','all'):
                reports.append(_measure(d,process,baseline,mode))
                assert link.child is engine
    finally:
        _close(src)
    assert not (set(process.children(recursive=True))-baseline)
    return reports


def _compare_paint():
    from contextlib import ExitStack
    from unittest.mock import patch
    import json, sys, worker
    seeds = json.load(sys.stdin)
    assert len(seeds)==524
    worker.validate()
    assert worker.coating._sentinel_layers()
    worker.serve(dict(op='catalogue'))
    tx = worker.coating.tx
    with ExitStack() as guard:
        for obj, name in ((worker.banks, 'read'), (tx.gamefiles, 'read'), (tx, 'read'),
                          (tx, 'palettes'), (worker.appearance, 'meshes'),
                          (worker.native, 'packet'), (worker.emit, 'flight')):
            guard.enter_context(patch.object(obj,name,side_effect=AssertionError(name)))
        fast = [worker.serve(dict(op='appearance',seed=f'0x{x:016X}')) for x in seeds]
    for seed, out in zip(seeds, fast, strict=True):
        assert out['colours'] == worker.coating.pick(seed, verify=True), hex(seed)
        assert out['parts'] == worker.g.part_ids(seed), hex(seed)
        trace = worker.g.explain(seed)
        prefix = ['']
        expected = []
        for depth, group, choice, *_ in trace:
            path = prefix[depth] + group
            prefix[depth+1:] = [path+'/'+choice+'/']
            expected.append(dict(path=path,optionId=choice))
        assert out['selections'] == expected, hex(seed)
        worker.coating._recipe(out['colours'])
    worker.validate()


def paint_check():
    """Check the search shortcut against full material traversal for every eligible ship."""
    import inspect
    import subprocess
    from src.adapters.bootstrap import verified_executable
    source = require_live()
    try:
        exe = verified_executable(source.provider.root)
        stream = subprocess.check_output([exe, 'scan-sentinel', '--seed', '20270101',
                                          '--count', '10000', '--all'],
                                         stdin=subprocess.DEVNULL, timeout=300)
        items = map(json.loads, stream.splitlines())
        seeds = [int(r['seed'],16) for r in items if r.get('status')=='eligible']
        cmd = ("import sys; sys.path[:0]=sys.argv[1:]\n" + inspect.getsource(_compare_paint)
               + "\n_compare_paint()")
        root = source.model.root
        subprocess.run([source.model.executable,'-s','-B','-X','utf8','-c',cmd,
                        root,root.parent/'adapters'],cwd=root,check=True,
                       input=json.dumps(seeds).encode(),timeout=300)
        print('Full and filtered material selection agreed on',len(seeds),'eligible ships.')
    finally:
        _close(source)


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--paint',action='store_true')
    optional_cli(paint_check if parser.parse_args().paint else benchmark)
