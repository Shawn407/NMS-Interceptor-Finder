"""Bounded, ordered project searches. Only the controller writes checkpoints."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from threading import Condition, RLock
from time import monotonic, time_ns

from .sampler import Sampler, budget
from .verify import stale_hit, tier, verify
if __package__.startswith('src.'):
    from ..core.match import evidence, match
else:
    from core.match import evidence, match


_PRIORITY = {'purple': 0, 'gold': 1, 'rainbow': 2}


def _should_stop(search, hit):
    if search['mode'] != 'continuous':
        return False
    rule = search.get('stopRule', 'any' if search.get('stopOnMatch') else 'none')
    return rule == 'any' or rule in _PRIORITY and _PRIORITY[hit['tier']] >= _PRIORITY[rule]


def _priority(score):
    return _PRIORITY[tier(score)], score or 0


def _keep(hits, hit, priorities, source, rule):
    """Re-score the existing window only at first overflow under this rule."""
    if len(hits) == 100 and not priorities:
        rows = getattr(source.model, 'rows', None)
        for old in hits:
            if stale_hit(source, old, source.identity):
                priorities.append((-1, 0))
                continue
            ok, score = match(rule, evidence(old, rows))
            priorities.append(_priority(score) if ok else (-1, 0))
    hits.append(hit)
    if priorities:
        priorities.append(_priority(hit['score']))
        # Both lists retain settlement order, so the oldest tie goes first.
        remove = priorities.index(min(priorities))
        del priorities[remove]
        del hits[remove]


def _retry(function, *args):
    for attempt in range(3):
        try:
            return function(*args)
        except InterruptedError:
            raise
        except Exception:
            if attempt == 2:
                raise


def _check_replacement(row, expected):
    """The confirmation applies to one observed task, never to a later one."""
    if expected is not None:
        if type(expected) is not int or expected != row['generation']:
            raise ValueError('任务状态已经变化，请重新核对后再确认')
    elif row['job'].get('status') in ('running', 'paused', 'blocked'):
        raise ValueError('项目有未完成的任务。请先确认结束该任务，或另存为新项目')


def _previous_version(row, source):
    """Only explicit predecessors with the same build and environment can resume."""
    previous = getattr(source.provider, 'previous_version', None)
    if not previous or not source.identity:
        return None
    name, build, current, environment = source.identity
    for old in getattr(source.provider, 'predecessors', (previous,)):
        if old != current and row.get('identity') == [name, build, old, environment]:
            return old


def _current_job(row, previous):
    job = deepcopy(row['job'])
    if previous and job:
        old = {k: job.get(k, 0) for k in ('done', 'valid', 'hits', 'checks')}
        job.update(legacy=dict(old, version=previous), valid=0, hits=0, checks=0)
    return job


def _job_status(row, source):
    job = _current_job(row, _previous_version(row, source))
    return dict(job, generation=row['generation']) if job else {}


def _upgraded_stats(row, previous):
    # Editing a legacy task may clear its job before the first new launch.
    # Archive both counters once, without changing the saved provider identity.
    stats = row.get('stats') or {}
    if stats.get('legacy', {}).get('version') == previous:
        return deepcopy(stats)
    job = _current_job(row, previous).get('legacy')
    old = dict(stats or job or {}, version=previous, job=job)
    return dict(done=old.get('done', 0), valid=0, hits=0, legacy=old)


def _reset_stats(row):
    legacy = row.get('stats', {}).get('legacy')
    row['stats'] = dict(done=0, valid=0, hits=0)
    if legacy:
        row['stats']['legacy'] = legacy


def _signature(hits):
    """Only retained results affect the UI, including changes within a full window."""
    content = json.dumps(hits[-100:], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return sha256(content.encode()).hexdigest()


class _Check:
    """Count second-stage calls separately for each project."""
    def __init__(self, source):
        self.source = source
        self.provider = source.provider
        self.model = getattr(source, 'model', None)
        self.build = source.build
        self.identity = source.identity
        self.calls = 0

    def confirm(self, key):
        self.calls += 1
        return self.source.confirm(key)

    def run(self, key, base, rule):
        for attempt in range(3):
            verdict=verify(self,key,base,rule)
            if verdict.kind!='provider_error':
                break
        return verdict,self.calls


class Jobs:
    WINDOW = 32
    LIMIT = 8

    def __init__(self, store, source):
        self.store = store
        self.source = source
        self.lock = RLock()
        self._revealed = Condition(self.lock)
        self._seq = 0
        self._events = deque(maxlen=800)
        self.controllers = ThreadPoolExecutor(self.LIMIT)
        self.parallelism = getattr(source.provider,'parallelism',0)
        if self.parallelism:
            self.WINDOW = max(32, self.parallelism*12)
        self.workers = ThreadPoolExecutor(max(4,self.parallelism+1))
        self.running = {}
        self.signatures = {}  # At most one digest per running project.
        self.shared = {}
        self.closed = False
        self.errors = {}

    def _publish(self, project, hit):
        """Called under the settlement lock only after the hit has committed."""
        self._seq += 1
        self._events.append(dict(seq=self._seq, id=project, portal=hit['portal'],
                                 at=time_ns()//1_000_000))
        self._revealed.notify_all()

    def reveals(self, since, wait):
        """Return an independent cursor snapshot. Never replay persisted history on startup."""
        with self._revealed:
            if wait:
                self._revealed.wait_for(lambda: self.closed or self._seq != since, timeout=2)
            events = []
            for event in reversed(self._events):
                if event['seq'] <= since:
                    break
                events.append(event.copy())
            events.reverse()
            return dict(seq=self._seq, events=events)

    def _read(self, project):
        record = self.store.get(project)
        job = record['job']
        if job.get('status') == 'running':
            # The app was closed between checkpoints. Never restart implicitly.
            job.update(status='paused', inFlight=0, speed=0)
        if project in self.errors:
            job.update(status='blocked', error=self.errors[project], inFlight=0, speed=0)
        return record

    def status(self, project):
        with self.lock:
            current = self.running.get(project)
            record = current[0] if current else self._read(project)
            return _job_status(record, self.source)

    def watch(self, project, *, results=False):
        """Read one coherent settlement, without touching SQLite for active jobs."""
        with self.lock:
            current = self.running.get(project)
            if current:
                row, sampler, _ = current
                count = sampler.count
                if project not in self.signatures:
                    self.signatures[project] = _signature(row['hits'])
                signature = self.signatures[project]
            else:
                row = self._read(project)
                count = (row['progress'] or {}).get('count', 0)
                signature = _signature(row['hits'])
            snapshot = dict(id=project, job=_job_status(row, self.source), count=count, signature=signature)
            if results:
                snapshot.update(doc=deepcopy(row['doc']), identity=row.get('identity'),
                                hits=deepcopy(row['hits'][-100:]))
            return snapshot

    def save_design(self, project, doc, replace_generation=None):
        with self.lock:
            current = self.running.get(project)
            row = current[0] if current else self._read(project)
            if doc == row['doc']:
                return
            _check_replacement(row, replace_generation)
            # Save a separate row under the settlement lock. A failed transaction
            # must leave the controller, pending work and last checkpoint intact.
            replacement = dict(row, doc=deepcopy(doc), generation=row['generation']+1, job={})
            previous = _previous_version(row, self.source)
            if previous:
                replacement['stats'] = _upgraded_stats(row, previous)
            if current:
                replacement['progress'] = current[1].dump()
            if (doc['filter'] != row['doc']['filter']
                    or doc['search']['scope'] != row['doc']['search']['scope']):
                if replacement.get('stats', {}).get('legacy'):
                    _reset_stats(replacement)
                else:
                    replacement.pop('stats', None)
            self.store.save(replacement)
            if current:
                self._detach(project, cancel=True)
            self.errors.pop(project, None)

    def start(self, project, doc, replace_generation=None):
        return self._launch(project, deepcopy(doc), replace_generation)

    def resume(self, project):
        return self._launch(project, None)

    def _launch(self, project, doc, replace_generation=None):
        with self.lock:
            self.source.require()
            if self.closed or len(self.running) >= self.LIMIT:
                raise ValueError('调度器已关闭或达到并行项目上限')
            if project in self.running:
                raise ValueError('请先停止现有任务')
            row = self._read(project)
            identity = list(self.source.identity)
            previous = _previous_version(row, self.source)
            if row.get('identity') and row['identity'] != identity and not previous:
                raise ValueError('来源、环境或构建已变化，请另建项目')
            s = Sampler(row['seed'], row['progress'])
            if previous:
                # The existing seed, settled prefix and remaining budget remain valid.
                # Only this launch transaction commits the change of evidence version.
                row['stats'] = _upgraded_stats(row, previous)
                row['job'] = _current_job(row, previous)
            if doc is None:
                if row['job'].get('status') not in ('paused', 'blocked'):
                    raise ValueError('没有可恢复的任务')
                doc = row['doc']
            else:
                _check_replacement(row, replace_generation)
                search = doc['search']
                row['job'] = dict(done=0, valid=0, hits=0, checks=0, round=1,
                                  remaining=budget(search))
                if (not row.get('stats') or doc['filter'] != row['doc']['filter']
                        or search['scope'] != row['doc']['search']['scope']):
                    _reset_stats(row)
                row['doc'] = doc
            row['identity'] = identity
            row['generation'] += 1
            job = row['job']
            job.update(status='running', speed=0, inFlight=0, error='',
                       scopeRemaining=s.remaining(doc['search']['scope']))
            self.store.save(row)
            self.errors.pop(project, None)
            state = (row, s, deque())
            self.running[project] = state
            self.controllers.submit(self._run, project, state)
            return _job_status(row, self.source)

    def _issue(self, key):
        token = (self.source.identity, key)
        if token not in self.shared:
            bind=getattr(self.source.provider,'bind',None)
            base=bind(self.source.base) if bind else self.source.base
            self.shared[token] = [self.workers.submit(_retry, base, key), 0]
        entry = self.shared[token]
        entry[1] += 1
        return token, entry[0]

    def _release(self, token):
        entry = self.shared[token]
        entry[1] -= 1
        if not entry[1]:
            self.shared.pop(token)
            entry[0].cancel()

    def _detach(self, project, *, cancel):
        row, sampler, pending = self.running.pop(project)
        self.signatures.pop(project, None)
        for token, _ in pending:
            self._release(token)
        error = ''
        if cancel and not self.running:
            abort = getattr(self.source.provider, 'cancel', None)
            if callable(abort):
                try:
                    abort()
                except Exception:
                    error = '已停止写入，来源取消失败'
        return row, sampler, error

    def _finish(self, project, status, error=''):
        row, sampler, warning = self._detach(project, cancel=status in ('paused','stopped'))
        row['job'].update(status=status, error=warning or error, inFlight=0)
        row['progress'] = sampler.dump()
        row['generation'] += 1
        try:
            self.store.save(row)
        except Exception:
            self.errors[project] = '进度写入失败，修复后可从最近检查点恢复'
            raise ValueError(self.errors[project]) from None
        return _job_status(row, self.source)

    def _run(self, project, state):
        row, sampler, pending = state
        doc, job = row['doc'], row['job']
        search = doc['search']
        keys = sampler.keys(search['scope'])
        priorities = []
        first = job['done']
        started = saved = monotonic()
        interval,batch=(.75,512) if self.parallelism else (.5,256)
        key = None
        # Cold region queries can take up to the adapter's full response
        # timeout per attempt. Both stages retry at most three times.
        timeout = 30
        if getattr(self.source.provider, 'previous_version', None):
            timeout = min(180, max(timeout, 3*self.source.provider.timeout + 10))
        try:
            while True:
                with self.lock:
                    if self.running.get(project) is not state:
                        return
                    left = job['remaining']
                    limit = self.WINDOW if left is None else min(self.WINDOW, left)
                    while len(pending) < limit:
                        key = next(keys, None)
                        if key is None:
                            break
                        pending.append(self._issue(key))
                    job['inFlight'] = len(pending)
                    if not pending:
                        self._finish(project, 'done' if left == 0 else 'exhausted')
                        return
                    token, future = pending[0]
                key = token[1]
                base = future.result(timeout=timeout)
                hit, checks = None, 0
                if base['valid'] and base['inhabited']:
                    with self.lock:
                        if self.running.get(project) is not state:
                            return
                        run=_Check(self.source).run
                        if self.parallelism:
                            run=self.source.provider.bind(run)
                        else:
                            check=self.workers.submit(run,key,base,doc['filter'])
                    # Don't enqueue the ordered head behind the speculative window.
                    if self.parallelism:
                        verdict,checks=run(key,base,doc['filter'])
                    else:
                        verdict,checks=check.result(timeout=timeout)
                    if verdict.kind in ('unknown_evidence','provider_error'):
                        with self.lock:
                            if self.running.get(project) is state:
                                job['checks']+=checks
                                reason=verdict.reason or '来源故障或证据矛盾'
                                self._finish(project,'blocked',f'{reason} · 星系键 {key}，保留当前地址和额度，恢复后重试')
                        return
                    hit=verdict.hit
                with self.lock:
                    if self.running.get(project) is not state:
                        return
                    sampler.settle(key)
                    self._release(pending.popleft()[0])
                    now = monotonic()
                    job['done'] += 1
                    job['valid'] += int(base['valid'])
                    job['hits'] += int(hit is not None)
                    job['checks'] += checks
                    job['round'] = (job['done'] - 1) // search['batchSize'] + 1
                    job['speed'] = round((job['done']-first) / max(.001, now-started), 1)
                    job['scopeRemaining'] -= 1
                    if left is not None:
                        job['remaining'] -= 1
                    stats = row['stats']
                    stats['done'] += 1
                    stats['valid'] += int(base['valid'])
                    stats['hits'] += int(hit is not None)
                    if hit is not None:
                        _keep(row['hits'], hit, priorities, self.source, doc['filter'])
                        self.signatures.pop(project, None)
                        if _should_stop(search, hit):
                            self._finish(project, 'done')
                            self._publish(project, hit)
                            return
                    if hit is not None or job['done'] % batch == 0 or now-saved >= interval:
                        row['progress'] = sampler.dump()
                        self.store.save(row)
                        if hit is not None:
                            self._publish(project, hit)
                        saved = now
        except Exception:
            with self.lock:
                if self.running.get(project) is state:
                    where = f' · 星系键 {key}' if key is not None else ''
                    self._finish(project, 'blocked', '生成、核验或保存失败'+where+'，请检查来源和磁盘后恢复')

    def pause(self, project):
        with self.lock:
            if project not in self.running:
                raise ValueError('任务没有运行')
            return self._finish(project, 'paused')

    def stop(self, project):
        with self.lock:
            if project in self.running:
                return self._finish(project, 'stopped')
            row = self._read(project)
            if self.parallelism and not self.running:
                self.source.provider.cancel()
            if row['job'].get('status') in ('paused', 'blocked'):
                row['generation'] += 1
                row['job'].update(status='stopped', error='', speed=0)
                self.store.save(row)
                self.errors.pop(project, None)
            return _job_status(row, self.source)

    def close(self):
        with self.lock:
            self.closed = True
            self._revealed.notify_all()
            for project in list(self.running):
                try:
                    self.pause(project)
                except ValueError:
                    # The last successful transactional checkpoint remains valid.
                    pass
        self.controllers.shutdown(wait=False, cancel_futures=True)
        self.workers.shutdown(wait=False, cancel_futures=True)
