"""Mirror the exact pinned package paths. Never execute or trust index metadata."""
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection, responses
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, build_opener, getproxies


MIRRORS = (
    ('清华镜像源', 'https://pypi.tuna.tsinghua.edu.cn/simple'),
    ('阿里云镜像源', 'https://mirrors.aliyun.com/pypi/simple'),
    ('腾讯云镜像源', 'https://mirrors.cloud.tencent.com/pypi/simple'),
    ('中科大镜像源', 'https://pypi.mirrors.ustc.edu.cn/simple'),
    ('PyPI 官方源', 'https://pypi.org/simple'),
)
_DIRECT = '网络或代理连接异常，已切换到直连模式。'


class MirrorError(RuntimeError):
    """The whole download failed. Details are in the caller's diagnostic list."""


class _Corrupt(ValueError):
    pass


class _ProxyError(OSError):
    pass


class _Connection(HTTPSConnection):
    def connect(self):
        super().connect()
        self.sock.settimeout(15)


class _HTTPS(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Connection, req, context=self._context)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _open(url, direct):
    # An explicit empty ProxyHandler also bypasses the Windows registry.
    proxies = {}
    if not direct:
        settings = getproxies()
        proxy = settings.get('https') or settings.get('all')
        if proxy:
            if '://' in proxy and proxy.split('://', 1)[0].lower() not in ('http', 'https'):
                raise _ProxyError('unsupported proxy protocol')
            proxies['https'] = proxy
    return build_opener(ProxyHandler(proxies), _NoRedirect(), _HTTPS()).open(url, timeout=8)


def _endpoints(spec):
    from .bootstrap import WHEELS, _EMBED
    if spec == _EMBED:
        return 'Python', (('Python 官方源', spec[0]),) * 2
    if spec not in WHEELS:
        raise MirrorError('此组件不在本版本的下载清单中。')
    # The four Simple indexes link to ../../packages/<same pinned PyPI path>.
    # Using those exact paths avoids fetching multi-megabyte index pages.
    path = urlsplit(spec[0]).path
    urls = [(name, base.removesuffix('/simple') + path) for name, base in MIRRORS[:-1]]
    urls.append((MIRRORS[-1][0], spec[0]))
    return path.rsplit('/', 1)[1].split('-', 1)[0], urls


def _proxy_failure(exc):
    if isinstance(exc, HTTPError):
        return exc.code == 407
    if isinstance(exc, _Corrupt):
        return False
    cause = getattr(exc, 'reason', exc)
    if isinstance(cause, (ConnectionError, _ProxyError)):
        return True
    hint = (type(cause).__name__ + ' ' + str(cause)).lower()
    if any(s in hint for s in ('socks', 'proxy', 'tunnel connection failed',
                                'connection reset', 'connection refused', '10054', '10061')):
        return True
    # A configured gateway can also time out, fail DNS or break TLS setup.
    settings = getproxies()
    return bool(settings.get('https') or settings.get('all'))


def _detail(exc):
    # Keep standard status, OS codes and common messages. Raw reasons can
    # contain credentials, local addresses, paths or server-supplied text.
    if isinstance(exc, HTTPError):
        return f'HTTP {exc.code} {responses.get(exc.code, "")}'.rstrip()
    if isinstance(exc, _Corrupt):
        return str(exc)
    cause = getattr(exc, 'reason', exc)
    if isinstance(cause, ssl.SSLCertVerificationError):
        detail = 'CERTIFICATE_VERIFY_FAILED'
        for reason in ('certificate has expired', 'certificate is not yet valid',
                       'unable to get local issuer certificate', 'self-signed certificate'):
            if reason in str(cause):
                return detail + ' · ' + reason
        return detail
    if isinstance(cause, TimeoutError) or 'timed out' in str(cause).lower():
        return 'TimeoutError · timed out'
    if isinstance(cause, socket.gaierror):
        return 'getaddrinfo failed'
    if isinstance(cause, _ProxyError):
        return 'ProxyError · unsupported proxy protocol'
    if isinstance(cause, str):
        return 'ProxyError' if _proxy_failure(exc) else 'URLError'
    error = type(cause).__name__
    if code := getattr(cause, 'winerror', None):
        return f'{error} · WinError {code}'
    if code := getattr(cause, 'errno', None):
        return f'{error} · errno {code}'
    return error


def fetch(spec, advance, cancel, announce, diagnostics):
    """Fetch one pinned payload. The diagnostic list belongs to a single install."""
    component, urls = _endpoints(spec)
    _, size, digest = spec
    high = 0
    direct = _DIRECT in diagnostics
    while True:
        for index, (name, url) in enumerate(urls, 1):
            if cancel.is_set():
                raise InterruptedError
            mode = '直连' if direct else '默认网络'
            label = f'{component} · {name} · {mode}'
            announce(f'正在从{name}下载 {component}（{index}/{len(urls)}） · {mode}')
            data = bytearray()
            try:
                with _open(url, direct) as response:
                    while len(data) <= size:
                        if cancel.is_set():
                            raise InterruptedError
                        chunk = response.read1(min(131072, size + 1 - len(data)))
                        if not chunk:
                            break
                        data.extend(chunk)
                        done = min(len(data), size)
                        if done > high:
                            advance(done - high)
                            high = done
                if cancel.is_set():
                    raise InterruptedError
                if len(data) != size:
                    raise _Corrupt('文件大小不符')
                if sha256(data).hexdigest() != digest:
                    raise _Corrupt('SHA-256 校验未通过')
            except (InterruptedError, PermissionError):
                raise
            except (OSError, HTTPException, ValueError) as exc:
                if isinstance(exc, HTTPError):
                    exc.close()
                if cancel.is_set():
                    raise InterruptedError from exc
                diagnostics.append(f'{label} · {_detail(exc)}')
                if not direct and _proxy_failure(exc):
                    direct = True
                    diagnostics.append(_DIRECT)
                    break
                continue
            diagnostics.append(f'{label} · 校验通过')
            return bytes(data)
        else:
            raise MirrorError(f'{component} 下载失败，请检查网络后重试或导入离线组件包。')
