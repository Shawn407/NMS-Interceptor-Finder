"""Synchronous, HTTPS-only WinHTTP transport for the pinned engine release."""
from contextlib import ExitStack, contextmanager
import ctypes as ct
from ctypes import wintypes as wt
import sys
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit

from . import offline


_AUTOMATIC_PROXY, _NO_PROXY = 4, 1
_SECURE = 0x00800000
_REDIRECT_POLICY, _NEVER = 88, 0
_ENABLE_FEATURE, _SSL_REVOCATION = 79, 1
_STATUS_CODE, _LOCATION, _CONTENT_LENGTH = 19, 33, 5
_HEADER_NOT_FOUND = 12150
_SECURE_FAILURE = 0x00010000
# WINHTTP_CALLBACK_STATUS_FLAG_INVALID_CA and CERT_DATE_INVALID only.
_CHAIN_ERRORS = 0x08 | 0x20


class NativeError(OSError):
    def __init__(self, code, flags=0):
        super().__init__(f'WinHTTP {code}')
        self.code = code
        self.flags = flags

    @property
    def chain_error(self):
        return self.code in (12037, 12045) or (
            self.code == 12175 and bool(self.flags) and not self.flags & ~_CHAIN_ERRORS)

    @property
    def network_error(self):
        return self.code in (12002, 12007, 12029, 12030, 12031, 12166, 12167, 12178, 12180)


class _Api:
    def __init__(self):
        # Restrict DLL lookup to System32.
        dll = ct.WinDLL('winhttp.dll', use_last_error=True, winmode=0x800)
        ptr, string, word, dword, boolean = ct.c_void_p, wt.LPCWSTR, wt.WORD, wt.DWORD, wt.BOOL

        def bind(name, result, *args):
            fn = getattr(dll, 'WinHttp' + name)
            fn.argtypes, fn.restype = args, result
            return fn

        self.open = bind('Open', ptr, string, dword, string, string, dword)
        self.connect = bind('Connect', ptr, ptr, string, word, dword)
        self.request = bind('OpenRequest', ptr, ptr, string, string, string, string, ptr, dword)
        self.timeouts = bind('SetTimeouts', boolean, ptr, ct.c_int, ct.c_int, ct.c_int, ct.c_int)
        self.option = bind('SetOption', boolean, ptr, dword, ptr, dword)
        self.callback = bind('SetStatusCallback', ptr, ptr, ptr, dword, ct.c_size_t)
        self.send = bind('SendRequest', boolean, ptr, string, dword, ptr, dword, dword, ct.c_size_t)
        self.receive = bind('ReceiveResponse', boolean, ptr, ptr)
        self.query = bind('QueryHeaders', boolean, ptr, dword, string, ptr, ptr, ptr)
        self.read = bind('ReadData', boolean, ptr, ptr, dword, ptr)
        self.close = bind('CloseHandle', boolean, ptr)

    def header(self, request, field):
        buf = ct.create_unicode_buffer(16384)
        size = wt.DWORD(ct.sizeof(buf))
        if not self.query(request, field, None, buf, ct.byref(size), None):
            code = ct.get_last_error()
            if field == _CONTENT_LENGTH and code == _HEADER_NOT_FOUND:
                return None
            raise NativeError(code)
        return buf.value


def _require(value, flags=0):
    if not value:
        raise NativeError(ct.get_last_error(), flags)
    return value


class _Body:
    def __init__(self, api, request):
        self.api, self.request = api, request
        self.headers = {'Content-Length': api.header(request, _CONTENT_LENGTH)}

    def read1(self, size):
        buf = ct.create_string_buffer(size)
        count = wt.DWORD()
        _require(self.api.read(self.request, buf, size, ct.byref(count)))
        return buf.raw[:count.value]


@contextmanager
def open_release(url, direct, cancel, allow_redirect):
    if url != offline.RELEASE_URL:
        raise ValueError('Invalid release endpoint')
    if sys.platform != 'win32':
        raise NotImplementedError('WinHTTP requires Windows')
    api = _Api()
    flags = 0

    # WinHTTP reports multiple different certificate failures as error 12175.
    # Observe the cause without changing the validation decision.
    @ct.WINFUNCTYPE(None, ct.c_void_p, ct.c_size_t, wt.DWORD, ct.c_void_p, wt.DWORD)
    def secure_status(handle, context, status, info, length):
        nonlocal flags
        if status == _SECURE_FAILURE and info and length == ct.sizeof(wt.DWORD):
            flags |= wt.DWORD.from_address(info).value

    with ExitStack() as session:
        mode = _NO_PROXY if direct else _AUTOMATIC_PROXY
        client = _require(api.open('NMS-Interceptor-Finder', mode, None, None, 0))
        session.callback(api.close, client)
        _require(api.timeouts(client, 8000, 8000, 15000, 15000))
        for _ in range(5):
            offline.check(cancel)
            dest = urlsplit(url)
            path = dest.path or '/'
            if dest.query:
                path += '?' + dest.query
            with ExitStack() as hop:
                connection = _require(api.connect(client, dest.hostname, 443, 0))
                hop.callback(api.close, connection)
                request = _require(api.request(connection, 'GET', path, None, None, None, _SECURE))
                hop.callback(api.close, request)
                for option, value in ((_REDIRECT_POLICY, _NEVER), (_ENABLE_FEATURE, _SSL_REVOCATION)):
                    data = wt.DWORD(value)
                    _require(api.option(request, option, ct.byref(data), ct.sizeof(data)))
                if api.callback(request, secure_status, _SECURE_FAILURE, 0) == ct.c_void_p(-1).value:
                    raise NativeError(ct.get_last_error())
                _require(api.send(request, None, 0, None, 0, 0, 0), flags)
                offline.check(cancel)
                _require(api.receive(request, None), flags)
                status = int(api.header(request, _STATUS_CODE))
                if status == 200:
                    yield _Body(api, request)
                    return
                if status in (301, 302, 303, 307, 308):
                    location = api.header(request, _LOCATION)
                    target = urljoin(url, location)
                    if allow_redirect(url, target):
                        url = target
                        continue
                raise HTTPError(offline.RELEASE_URL, status, 'Rejected response', {}, None)
    raise HTTPError(offline.RELEASE_URL, 302, 'Redirect limit reached', {}, None)
