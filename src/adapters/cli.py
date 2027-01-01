"""Protocol 1 client. One pipe and one active computation per CLI instance."""
from concurrent.futures import ThreadPoolExecutor
from itertools import count
import json
from threading import Lock

from . import process
from .bootstrap import verified_executable
from .installation import BUILD
from .offline import VERSION

MODES = ('low', 'balanced', 'max')


class LoadChanged(Exception):
    """The active address stream was deliberately retired by a mode change."""


class Connection:
    def __init__(self, root):
        self.root = root
        self._mode = 'balanced'
        self._retired = None
        self.telemetry = {}
        self.bus = Lock()
        self.guard = Lock()
        self.child = self.owner = None
        self.closed = False
        self.ids = count()
        self.reader = ThreadPoolExecutor(1, thread_name_prefix='engine-pipe')

    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self, value):
        if value not in MODES:
            raise ValueError('未知计算负载')
        with self.guard:
            if value == self._mode:
                return
            self._mode = value
            # A ten-thousand item stream might still have several seconds left.
            # Retire only a jobs stream. Lookup, lucky and locator own their
            # cancellation independently and pick up this mode on their next call.
            if self.child and getattr(self.owner, 'owner', None) == 'jobs':
                self._retired = self.child
                self._drop()

    def _drop(self):
        self.telemetry = {}
        child, self.child = self.child, None
        if child:
            process.stop(child)

    def interrupt(self, owner, retire=True):
        # A cancelled project must not terminate a locator or another draw.
        with self.guard:
            if self.owner is owner or (retire and self.owner is None):
                self._drop()

    def close(self):
        with self.guard:
            self.closed = True
            self._drop()
        self.reader.shutdown(wait=True, cancel_futures=True)

    def _stream(self, child, request, epoch, consume):
        ident = str(next(self.ids))
        line = json.dumps(dict(request, id=ident, protocol=1), separators=(',',':'), allow_nan=False)
        child.stdin.write(line.encode('utf-8') + b'\n')
        child.stdin.flush()
        active = False
        number = ordinal = scanned = 0
        shapes = request.get('shapes')
        def checked_progress(msg):
            nonlocal scanned
            value = msg['scanned']
            if type(value) is not int or value < max(scanned,ordinal) or (shapes and value > msg['total']):
                return False
            scanned = value
            if shapes:
                return (sum(msg['counts'].values()) == value and
                        sum(msg['counts'][k] for k in shapes) == number)
            return value == number
        while not epoch.is_set():
            raw = child.stdout.readline(65537)
            if len(raw)>65536 or not raw.endswith(b'\n'):
                raise RuntimeError('引擎响应中断或超出长度限制')
            message = json.loads(raw)
            if message.get('id') != ident:
                raise RuntimeError('收到其他任务的结果')
            event = message['event']
            if event == 'error':
                raise ValueError(message['message'])
            if event == 'done':
                if request['op']=='hello':
                    if message.get('protocol')!=1 or message.get('version')!=VERSION:
                        raise RuntimeError('请导入匹配的独立引擎版本')
                elif not active or message.get('cancelled'):
                    raise InterruptedError('任务中止')
                elif request['op']=='doctor':
                    if not message.get('ok') or message['gameBuild']!=BUILD:
                        raise RuntimeError('引擎与游戏版本不匹配')
                elif not checked_progress(message) or scanned!=message['total']:
                    raise RuntimeError('计算结果不完整')
                return message
            if event=='started' and not active:
                active=True
                if request['op']!='doctor' and (message['dimension']!=request['dimension'] or
                        message['load']!=request['load'] or not 1<=message['threads']<=64):
                    raise RuntimeError('维度或负载不一致')
                owner=getattr(self.owner,'owner',None)
                if ((owner=='living-search' and request['op'] in ('scan-sentinel','locate'))
                        or (owner=='jobs' and request['op']=='scan-sentinel')):
                    actual = message['threads']
                    target = message.get('targetThreads', actual)
                    ceiling = message.get('memoryThreadLimit', 64)
                    if (any(type(n) is not int or not 1<=n<=64 for n in (actual,target,ceiling))
                            or actual>min(target,ceiling)):
                        raise RuntimeError('引擎线程数与负载上限不符')
                    if self.child is child:
                        sample = dict(threads=actual, targetThreads=target,
                                      memoryThreadLimit=ceiling, load=message['load'])
                        if owner=='living-search':
                            self.owner.living_load=sample
                        else:
                            self.telemetry=sample
                if request['op']=='locate' and (message['portal']!=request['portal'] or message['kind']!=request['kind']):
                    raise RuntimeError('定位门码或船型不一致')
            elif active and event=='item':
                number+=1
                pos = message['ordinal']
                if (type(pos) is not int or pos<=max(ordinal,scanned)
                        or (not shapes and pos!=number) or (shapes and message['shape'] not in shapes)):
                    raise RuntimeError('引擎返回了重复或乱序记录')
                ordinal = pos
            elif not active or event!='progress' or not checked_progress(message):
                raise RuntimeError('引擎进度不一致')
            consume(message)
        raise InterruptedError

    def execute(self, owner, epoch, request, consume):
        with self.bus:
            with self.guard:
                if self.closed or epoch.is_set():
                    raise InterruptedError
                fresh=self.child is None
                if fresh:
                    path=verified_executable(self.root)
                    if not path:
                        raise ValueError('计算引擎校验失败，请重新导入独立引擎包')
                    self.child=process.start([path,'serve'],self.root)
                child=self.child
                self.owner=owner
            def receive():
                if fresh:
                    for op in ('hello','doctor'):
                        self._stream(child,dict(op=op),epoch,lambda _:None)
                return self._stream(child,dict(request,load=self.mode),epoch,consume)
            try:
                return self.reader.submit(receive).result(timeout=300)
            except Exception:
                with self.guard:
                    changed = self._retired is child
                    self._drop()
                if epoch.is_set() or self.closed:
                    raise InterruptedError('查询已取消') from None
                if changed:
                    raise LoadChanged from None
                raise
            finally:
                with self.guard:
                    self._retired = None
                    self.owner=None
