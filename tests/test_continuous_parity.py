"""Opt-in comparison of packaged and working-tree search results.

Run python -B -m tests.test_continuous_parity --old-runtime DIR --old-engine DIR.
Set NMS_ENGINE_DIR to the new verified engine directory. Each segment runs
in a fresh process. All SQLite files and traces live in a temporary directory.
"""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from itertools import islice
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _segment(runtime, data, seed, count, pause_at):
    """Run the actual scheduler. Only bound the sampler's end, never its batches."""
    sys.path.insert(0, str(runtime))
    from src import main
    from src.adapters import pool
    from src.adapters.bootstrap import engine_root
    from src.adapters.private import installed_source
    from src.search import jobs
    from src.search.sampler import Sampler
    from src.search.verify import portal

    assert Path(main.__file__).resolve() == runtime / 'src/main.py'
    source = installed_source(engine_root())
    with ExitStack() as stack:
        for owner in (source.provider, source.model):
            if owner:
                stack.callback(owner.close)
        if source.status != 'ready':
            raise RuntimeError(source.reason or 'Real engine and game resources required')
        app = stack.enter_context(main._services(data, source))
        previous = app.store.list()
        if previous:
            record, = previous
            assert record['job']['status'] == 'paused' and record['seed'] == seed
            doc = record['doc']
        else:
            doc = app.checked(json.loads((runtime / 'examples/compact-basic.json').read_bytes()))
            doc['search'].update(mode='continuous', stopRule='none', stopOnMatch=False)
            record = app.store.create(doc, seed=seed)
        project = record['id']
        offset = record['job'].get('done', 0)
        decoded, settled, matched = {}, [], {}
        decode, keep = pool.decode, jobs._keep

        def observe_decode(key, item, galaxy):
            row = decode(key, item, galaxy)
            # Request IDs and batch-local positions necessarily differ across windows.
            raw = {k: v for k, v in item.items() if k not in ('id', 'ordinal')}
            decoded[key] = (item['input'], item['status'], _digest((raw, row)))
            return row

        class Prefix(Sampler):
            def keys(self, scope):
                return islice(super().keys(scope), count - self.count)

            def settle(self, key):
                super().settle(key)
                settled.append(decoded.pop(key))

        def observe_hit(hits, hit, *args):
            assert hit['portal'][1:] == settled[-1][0][1:]
            assert hit['selections'] and hit['colours'] and 'score' in hit
            matched[len(settled)] = _digest(hit)
            return keep(hits, hit, *args)

        stack.enter_context(patch.object(pool, 'decode', observe_decode))
        stack.enter_context(patch.object(jobs, 'Sampler', Prefix))
        stack.enter_context(patch.object(jobs, '_keep', observe_hit))
        if previous:
            app.jobs.resume(project)
        else:
            app.jobs.start(project, doc)

        deadline = monotonic() + 300
        while True:
            job = app.jobs.status(project)
            if job['status'] != 'running':
                break
            if pause_at and job['done'] >= pause_at:
                job = app.jobs.pause(project)
                break
            if monotonic() > deadline:
                raise TimeoutError(job)
            sleep(.005)
        assert job['status'] == ('paused' if pause_at else 'exhausted'), job
        saved = app.store.get(project)
        end = offset + len(settled)
        assert saved['job']['done'] == job['done'] == saved['progress']['count'] == end
        assert (pause_at <= end < count) if pause_at else end == count

        # Only settled rows count. Omit speculative items from the cancelled tail.
        with (data / 'trace').open('a', encoding='ascii') as trace:
            for i, row in enumerate(settled, 1):
                print(*row, matched.get(i, '-'), file=trace)

        # Independent ordered replay checks each durable SQLite checkpoint.
        replay = Sampler(seed)
        stream = replay.keys(doc['search']['scope'])
        hits = []
        valid = eligible = 0
        with (data / 'trace').open(encoding='ascii') as trace:
            for entry in trace:
                code, status, _, hit = entry.split()
                key = next(stream)
                assert portal(key, 1) == code, (replay.count + 1, code)
                replay.settle(key)
                valid += status not in ('outOfRange', 'special')
                eligible += status == 'eligible'
                if hit != '-':
                    hits.append(hit)
        assert replay.dump() == saved['progress']
        stats = dict(done=end, valid=valid, hits=len(hits))
        assert saved['stats'] == stats == {k: saved['job'][k] for k in stats}
        # compact-basic has no preferences, so equally ranked hits retain the newest 100.
        assert [_digest(h) for h in saved['hits']] == hits[-100:]
        canonical = {k: saved[k] for k in ('seed', 'progress', 'stats', 'hits', 'doc')}
        (data / 'checkpoint').write_text(_digest(canonical), encoding='ascii')
        print(data.name, job['status'], stats, 'eligible', eligible, flush=True)


def _run(folder, runtime, exe, engine, seed, count, pauses):
    folder.mkdir()
    env = dict(os.environ, NMS_ENGINE_DIR=str(engine))
    for end in (*pauses, 0):
        subprocess.run([str(exe), '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                        '_segment', str(runtime), str(folder), str(seed), str(count), str(end)],
                       cwd=folder, env=env, check=True, timeout=360)


def _compare(reference, other, count):
    with (reference / 'trace').open('rb') as a, (other / 'trace').open('rb') as b:
        for pos, (x, y) in enumerate(zip(a, b, strict=True), 1):
            if x != y:
                raise AssertionError((other.name, pos, x, y))
        assert pos == count
    assert (reference / 'checkpoint').read_bytes() == (other / 'checkpoint').read_bytes()
    print(other.name, count, 'ordered rows, full hit payloads and final checkpoint identical')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old-runtime', required=True, type=Path)
    parser.add_argument('--old-engine', required=True, type=Path)
    parser.add_argument('--seed', type=int, default=6364899593308379)
    parser.add_argument('--count', type=int, default=22528)
    args = parser.parse_args()
    if args.count < 22000 or not os.environ.get('NMS_ENGINE_DIR'):
        parser.error('Require --count >= 22000 and NMS_ENGINE_DIR')
    old = args.old_runtime.resolve(strict=True)
    repo = Path(__file__).resolve().parents[1]
    engine = Path(os.environ['NMS_ENGINE_DIR']).resolve(strict=True)
    with TemporaryDirectory(prefix='Finder-Parity-') as temp:
        root = Path(temp)
        reference = root / 'reference'
        _run(reference, old, old / 'python.exe', args.old_engine.resolve(strict=True),
             args.seed, args.count, ())
        for name, pauses in [('continuous', ()), ('reopened', (3321, 14893))]:
            _run(root / name, repo, sys.executable, engine, args.seed, args.count, pauses)
            _compare(reference, root / name, args.count)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O to enable comparison checks')
    if sys.argv[1:2] == ['_segment']:
        _segment(Path(sys.argv[2]), Path(sys.argv[3]), *map(int, sys.argv[4:]))
    else:
        main()
