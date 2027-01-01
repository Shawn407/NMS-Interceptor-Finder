"""GitHub Release client. Verify the complete pinned bundle on every attempt."""
from http.client import HTTPException, HTTPSConnection, responses
import socket
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, build_opener, getproxies

from . import offline, winhttp


_GITHUB = offline.RELEASE_URL
_DIRECT = '网络或代理连接异常，已切换到直连模式。'


def _host(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme!='https' or not parts.hostname or parts.port not in (None,443)
                or parts.username is not None or parts.password is not None or parts.fragment
                or '\\' in url or not url.isascii() or any(ord(c)<=32 or ord(c)==127 for c in url)):
            return None
        return parts.hostname
    except ValueError:
        return None


def endpoints():
    """One signed-off release URL for the application and browser copy button."""
    return (('GitHub 官方源', _GITHUB),)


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


def _allow_redirect(url, target):
    src, dst = _host(url), _host(target)
    github = {'release-assets.githubusercontent.com','objects.githubusercontent.com',
              'github-releases.githubusercontent.com'}
    return (src == 'github.com' and dst in github) or (src in github and dst == src)


class _ReleaseRedirect(HTTPRedirectHandler):
    # Both transports check every redirect before sending the signed URL.
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if _allow_redirect(req.full_url, newurl):
            return super().redirect_request(req,fp,code,msg,headers,newurl)
        return None


def _open(url, direct, *, context=None):
    # An explicit empty ProxyHandler also bypasses the Windows registry.
    proxies = {}
    if not direct:
        settings = getproxies()
        proxy = settings.get('https') or settings.get('all')
        if proxy:
            if '://' in proxy and proxy.split('://', 1)[0].lower() not in ('http', 'https'):
                raise _ProxyError('unsupported proxy protocol')
            proxies['https'] = proxy
    return build_opener(ProxyHandler(proxies), _ReleaseRedirect(), _HTTPS(context=context)).open(url, timeout=8)


def _native(url, direct, cancel):
    return winhttp.open_release(url, direct, cancel, _allow_redirect)


def _root_context():
    # A private subset of the original trust set. Never import the Windows CA
    # intermediate cache as anchors or change any system certificate store.
    default = ssl.create_default_context()
    roots = {der for der, kind, trust in ssl.enum_certificates('ROOT')
             if kind == 'x509_asn' and (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust)}
    now = time.time()
    allowed = []
    for der, info in zip(default.get_ca_certs(binary_form=True), default.get_ca_certs(), strict=True):
        if der in roots and ssl.cert_time_to_seconds(info['notBefore']) <= now <= ssl.cert_time_to_seconds(info['notAfter']):
            allowed.append(der)
    if not allowed:
        raise ssl.SSLError('No usable Windows TLS roots')
    # Supplying cadata prevents create_default_context from reloading CA.
    return ssl.create_default_context(cadata=b''.join(allowed))


def _open_roots(url, direct):
    return _open(url, direct, context=_root_context())


def _chain_error(exc):
    cause = getattr(exc, 'reason', exc)
    if isinstance(cause, winhttp.NativeError):
        return cause.chain_error
    if not isinstance(cause, ssl.SSLCertVerificationError):
        return False
    # Retry path-building and validity failures only. Never retry a rejected
    # identity, revoked certificate, signature, or key usage.
    code = getattr(cause, 'verify_code', None)
    if code is not None:
        return code in (2, 9, 10, 19, 20, 21, 27)
    return any(x in str(cause) for x in ('certificate has expired', 'certificate is not yet valid',
                                        'unable to get local issuer certificate'))


def _proxy_failure(exc):
    if isinstance(exc, HTTPError):
        return exc.code == 407
    if isinstance(exc, _Corrupt):
        return False
    cause = getattr(exc, 'reason', exc)
    if isinstance(cause, (ConnectionError, TimeoutError, _ProxyError)):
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
    if isinstance(cause, winhttp.NativeError):
        return f'WinHTTP {cause.code}' + (f' (TLS 0x{cause.flags:X})' if cause.flags else '')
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


def _read(response, cancel, advance):
    header = getattr(response,'headers',{}).get('Content-Length')
    length = int(header) if header is not None else None
    if length is not None and not 0 < length <= offline.MAX_PACK:
        raise _Corrupt('文件大小不符')
    data = bytearray()
    while True:
        offline.check(cancel)
        chunk = response.read1(131072)
        if not chunk:
            break
        if len(data) + len(chunk) > offline.MAX_PACK:
            raise _Corrupt('文件过大')
        data.extend(chunk)
        advance(len(data), length)
    offline.check(cancel)
    if length is not None and len(data) != length:
        raise _Corrupt('文件不完整')
    return bytes(data)


def fetch(progress, cancel, diagnostics):
    high = 3
    transports = (('', _open), ('Windows WinHTTP', _native), ('Windows ROOT', _open_roots))
    for name, opener in transports:
        for direct in (False, True):
            offline.check(cancel)
            mode = '直连' if direct else '默认网络'
            if name:
                mode = f'{name} · {mode}'
            label = f'GitHub 官方源 · {mode}'
            title = f'正在从 GitHub 下载独立引擎 · {mode}'
            progress(high, title)

            def advance(count, size):
                nonlocal high
                if size:
                    high = max(high, min(80, 3 + int(77 * count / size)))
                progress(high, f'{title} · {count/1e6:.2f} MB')

            try:
                stream = (opener(_GITHUB, direct, cancel) if opener is _native
                          else opener(_GITHUB, direct))
                with stream as response:
                    data = _read(response, cancel, advance)
                progress(81, '正在核验版本、协议和文件 SHA-256')
                members = offline.unpack(data, cancel)
            except (InterruptedError, PermissionError):
                raise
            except offline.IntegrityError as exc:
                diagnostics.append(f'{label} · {exc}')
                raise MirrorError(str(exc)) from exc
            except (OSError, HTTPException, ValueError) as exc:
                if isinstance(exc, HTTPError):
                    exc.close()
                offline.check(cancel)
                diagnostics.append(f'{label} · {_detail(exc)}')
                if _chain_error(exc):
                    break
                cause = getattr(exc,'reason',exc)
                if isinstance(cause, winhttp.NativeError):
                    transient = cause.network_error
                elif isinstance(cause, ssl.SSLError):
                    transient = False
                else:
                    transient = _proxy_failure(exc)
                if transient and not direct:
                    diagnostics.append(_DIRECT)
                    continue
                if transient and opener is _native:
                    break
                raise MirrorError('GitHub 下载失败，请检查网络后重试，或导入离线组件包。') from exc
            diagnostics.append(f'{label} · 校验通过')
            return members
    raise MirrorError('证书验证未通过，请检查网络和系统时间，或导入离线组件包。')
