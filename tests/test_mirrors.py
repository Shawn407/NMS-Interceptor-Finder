"""Offline mirror selection, integrity, cancellation and proxy recovery tests."""
import io
from hashlib import sha256
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from src.adapters import bootstrap, mirrors


class Mirrors(TestCase):
    def setUp(self):
        self.data = b'example wheel'
        self.spec = (bootstrap.WHEELS[0][0], len(self.data), sha256(self.data).hexdigest())
        self.progress, self.messages, self.log = [], [], []
        self.cancel = Event()
        self.enterContext(patch.object(bootstrap, 'WHEELS', (self.spec,)))
        self.enterContext(patch.object(mirrors, 'getproxies', return_value={}))

    def run_fetch(self, *responses):
        with patch.object(mirrors, '_open', side_effect=responses) as request:
            self.request = request
            return mirrors.fetch(self.spec, self.progress.append, self.cancel,
                                 self.messages.append, self.log)

    def test_primary_timeout_fallback_and_progress(self):
        class Partial(io.BytesIO):
            def read1(self, n):
                if self.tell():
                    raise TimeoutError('timed out')
                return super().read1(3)
        self.assertEqual(self.run_fetch(Partial(self.data), io.BytesIO(self.data)), self.data)
        self.assertEqual(sum(self.progress), len(self.data))
        self.assertIn('清华', self.messages[0])
        self.assertIn('1/5', self.messages[0])
        self.assertIn('阿里', self.messages[1])
        self.assertIn('timed out', self.log[0])
        self.assertIn('校验通过', self.log[-1])
        calls = self.request.call_args_list
        self.assertTrue(calls[0].args[0].startswith('https://pypi.tuna.tsinghua.edu.cn/packages/'))
        self.assertTrue(calls[1].args[0].startswith('https://mirrors.aliyun.com/pypi/packages/'))
        self.assertEqual([call.args[1] for call in calls], [False, False])

    def test_proxy_failure_restarts_with_first_source_then_stays_direct(self):
        failure = URLError('ProxyError: socks5://localhost:1/secret')
        self.run_fetch(TimeoutError(), failure, io.BytesIO(self.data))
        calls = self.request.call_args_list
        self.assertEqual([c.args[1] for c in calls], [False, False, True])
        self.assertEqual(calls[0].args[0], calls[2].args[0])
        self.assertIn('直连', self.messages[-1])
        self.assertNotIn('secret', str(self.log))
        self.run_fetch(io.BytesIO(self.data))
        self.assertIs(self.request.call_args.args[1], True)

    def test_malformed_proxy_bypassed_without_contacting_it(self):
        with patch.object(mirrors, 'getproxies', return_value={'https':'socks5://invalid.invalid'}), \
             patch.object(mirrors, 'build_opener') as op:
            op.return_value.open.return_value = io.BytesIO(self.data)
            actual = mirrors.fetch(self.spec, self.progress.append, self.cancel, self.messages.append, self.log)
        self.assertEqual(actual, self.data)
        op.assert_called_once()
        self.assertTrue(any(getattr(h, 'proxies', None) == {} for h in op.call_args.args))
        self.assertEqual(op.return_value.open.call_args.kwargs['timeout'], 8)
        self.assertIn('直连', self.log[-1])

    def test_reset_retries_direct_once(self):
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch(*[URLError(ConnectionResetError()) for _ in range(6)])
        self.assertEqual(self.request.call_count, 6)
        direct = [call.args[1] for call in self.request.call_args_list]
        self.assertEqual(direct, [False] + [True]*5)

    def test_mismatched_bytes_and_http_errors_reach_official_source_last(self):
        redirect = HTTPError(self.spec[0], 302, 'moved', {}, None)
        self.assertEqual(self.run_fetch(io.BytesIO(b'z'*len(self.data)), io.BytesIO(b''),
                         io.BytesIO(self.data + b'!'), redirect, io.BytesIO(self.data)), self.data)
        self.assertEqual(self.request.call_args.args, (self.spec[0], False))
        self.assertEqual(sum(self.progress), len(self.data))
        self.assertIn('SHA-256', self.log[0])
        self.assertIn('302', self.log[3])
        self.assertIn('官方', self.log[4])

    def test_exhaustion_redacts_unknown_details(self):
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch(*[URLError('private string') for _ in range(5)])
        self.assertEqual(len(self.log), 5)
        for (name, _), detail in zip(mirrors.MIRRORS, self.log, strict=True):
            self.assertIn(name, detail)
            self.assertNotIn('private', detail)

    def test_runtime_retries_and_unknown_url_never_requested(self):
        spec = (bootstrap._EMBED[0], self.spec[1], self.spec[2])
        with patch.object(bootstrap, '_EMBED', spec):
            self.spec = spec
            self.assertEqual(self.run_fetch(TimeoutError(), io.BytesIO(self.data)), self.data)
            self.assertEqual([c.args[0] for c in self.request.call_args_list], [spec[0]]*2)
        self.spec = ('https://example.invalid/other.whl', *spec[1:])
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch()
        self.request.assert_not_called()

    def test_cancel_stops_retry(self):
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            self.run_fetch()
        self.request.assert_not_called()

    def test_bad_certificate_does_not_disable_verification(self):
        import ssl
        exc = ssl.SSLCertVerificationError('certificate has expired')
        self.run_fetch(URLError(exc), io.BytesIO(self.data))
        self.assertIn('CERTIFICATE_VERIFY_FAILED', self.log[0])
        self.assertEqual([call.args[1] for call in self.request.call_args_list], [False, False])

    def test_http_proxy_authentication_failure_and_refused_port(self):
        for error in (HTTPError(self.spec[0], 407, 'auth required', {}, None),
                      URLError(ConnectionRefusedError())):
            with self.subTest(error=error):
                self.log.clear()
                self.run_fetch(error, io.BytesIO(self.data))
                self.assertEqual([call.args[1] for call in self.request.call_args_list], [False, True])
                self.assertIn('直连', self.log[-1])

    def test_redirects_blocked_and_socket_read_timeout(self):
        from unittest.mock import Mock
        self.assertIsNone(mirrors._NoRedirect().redirect_request(None, None, 302, 'redirect', {},
                                                                'https://example.invalid/'))
        conn = mirrors._Connection('example.invalid')
        conn.sock = Mock()
        with patch.object(mirrors.HTTPSConnection, 'connect'):
            conn.connect()
        conn.sock.settimeout.assert_called_once_with(15)

    def test_cancel_during_download_does_not_try_backup(self):
        with patch.object(mirrors, '_open', return_value=io.BytesIO(self.data)) as request:
            with self.assertRaises(InterruptedError):
                mirrors.fetch(self.spec, lambda n: self.cancel.set(), self.cancel,
                              self.messages.append, self.log)
        request.assert_called_once()
        self.assertFalse(self.log)
