"""Network recovery tests with no real network traffic."""
import io
import os
import ssl
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

from src.adapters import mirrors, offline
from tests.test_bootstrap import fixture


class Mirrors(TestCase):
    def setUp(self):
        self.data = fixture(self)
        self.messages, self.log = [], []
        self.cancel = Event()
        self.native = self.enterContext(patch.object(mirrors, '_native'))
        self.roots = self.enterContext(patch.object(mirrors, '_open_roots'))
        for fallback in (self.native, self.roots):
            fallback.side_effect = AssertionError('unexpected fallback')
        self.enterContext(patch.object(mirrors,'getproxies',return_value={}))
        self.sources = ';'.join(f'https://{host}/release/{offline.PACK_NAME}'
                                for host in ('gitee.com','gitcode.com'))
        self.enterContext(patch.dict(os.environ,NMS_ENGINE_MIRRORS=self.sources))

    def run_fetch(self, *responses):
        with patch.object(mirrors,'_open',side_effect=responses) as request:
            self.request = request
            return mirrors.fetch(lambda pct,msg:self.messages.append(msg),self.cancel,self.log)

    def test_primary_timeout_fallback_and_progress(self):
        class Partial(io.BytesIO):
            def read1(self,n):
                if self.tell():
                    raise TimeoutError('timed out')
                return super().read1(3)
        members = self.run_fetch(Partial(self.data),io.BytesIO(self.data))
        self.assertIn(offline.EXE,members)
        self.assertIn('GitHub',self.messages[0])
        self.assertIn('直连',self.messages[2])
        self.assertIn('timed out',self.log[0])
        self.assertIn('校验通过',self.log[-1])
        self.assertEqual([c.args for c in self.request.call_args_list],
                         [(mirrors._GITHUB,False),(mirrors._GITHUB,True)])

    def test_proxy_failure_only_retries_github_direct(self):
        failure = URLError('ProxyError: socks5://localhost:1/secret')
        self.run_fetch(failure,io.BytesIO(self.data))
        self.assertEqual([c.args for c in self.request.call_args_list],
                         [(mirrors._GITHUB,False),(mirrors._GITHUB,True)])
        self.assertIn('直连',self.log[-1])
        self.assertNotIn('secret',str(self.log))

    def test_malformed_proxy_bypassed_without_contacting_it(self):
        with patch.object(mirrors,'getproxies',return_value={'https':'socks5://invalid.invalid'}), \
             patch.object(mirrors,'build_opener') as op:
            op.return_value.open.return_value = io.BytesIO(self.data)
            actual = mirrors.fetch(lambda *_:None,self.cancel,self.log)
        self.assertIn(offline.EXE,actual)
        op.assert_called_once()
        self.assertTrue(any(getattr(h,'proxies',None)=={} for h in op.call_args.args))
        self.assertEqual(op.return_value.open.call_args.kwargs['timeout'],8)
        self.assertIn('直连',self.log[-1])

    def test_reset_retries_direct_once(self):
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch(*[URLError(ConnectionResetError()) for _ in range(4)])
        self.assertEqual(self.request.call_count,2)
        self.assertEqual([c.args[1] for c in self.request.call_args_list],[False,True])

    def test_untrusted_zip_and_rejected_redirect_never_try_third_party(self):
        wrong = fixture(self,alter=lambda m:m.update({'unicorn.dll':b'foreign'}),pin=False)
        redirect = HTTPError(mirrors._GITHUB,302,'moved',{},None)
        for response,reason in ((io.BytesIO(wrong),'SHA-256'),(redirect,'302')):
            self.log.clear()
            with self.assertRaises(mirrors.MirrorError):
                self.run_fetch(response)
            self.request.assert_called_once_with(mirrors._GITHUB,False)
            self.assertIn(reason,self.log[0])

    def test_exhaustion_redacts_unknown_details(self):
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch(*[URLError('private string') for _ in range(3)])
        self.assertEqual(len(self.log),1)
        for (name,_),detail in zip(mirrors.endpoints(),self.log,strict=True):
            self.assertIn(name,detail)
            self.assertNotIn('private',detail)

    def test_invalid_mirror_urls_are_never_requested(self):
        unsafe = [f'{prefix}/{offline.PACK_NAME}' for prefix in (
            'file://localhost','http://gitee.com','https://user:secret@example.com',
            'https://host.invalid:bad','https://[bad','https://example.invalid/x?token=secret')]
        unsafe += ['https://example.invalid/other.zip']
        with patch.dict(os.environ,NMS_ENGINE_MIRRORS=';'.join(unsafe)):
            self.run_fetch(io.BytesIO(self.data))
        self.request.assert_called_once_with(mirrors._GITHUB,False)

    def test_cancel_stops_retry(self):
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            self.run_fetch()
        self.request.assert_not_called()

    def test_bad_certificate_does_not_disable_verification(self):
        exc = ssl.SSLCertVerificationError('certificate has expired')
        self.native.side_effect = URLError(exc)
        self.roots.side_effect = URLError(exc)
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch(URLError(exc))
        self.native.assert_called_once()
        self.roots.assert_called_once()
        self.assertIn('CERTIFICATE_VERIFY_FAILED',self.log[0])
        self.assertEqual([call.args[1] for call in self.request.call_args_list],[False])
        context = mirrors._HTTPS()._context
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)

    def test_cert_failure_prefers_schannel_and_keeps_sha_checks(self):
        self.native.side_effect = [io.BytesIO(self.data)]
        self.assertIn(offline.EXE,self.run_fetch(URLError(ssl.SSLCertVerificationError('certificate has expired'))))
        self.native.assert_called_once_with(mirrors._GITHUB,False,self.cancel)
        self.roots.assert_not_called()
        self.assertIn('WinHTTP',self.log[-1])
        self.assertIn('校验通过',self.log[-1])
        self.assertTrue(any('Windows' in m for m in self.messages))

    def test_native_direct_then_root_on_network_errors(self):
        self.native.side_effect = [ConnectionRefusedError(),TimeoutError()]
        self.roots.side_effect = [io.BytesIO(self.data)]
        self.run_fetch(ssl.SSLCertVerificationError('certificate has expired'))
        self.assertEqual([c.args[1] for c in self.native.call_args_list],[False,True])
        self.roots.assert_called_once_with(mirrors._GITHUB,False)
        self.assertIn('ROOT',self.log[-1])

    def test_native_proxy_retry_success(self):
        self.native.side_effect = [HTTPError(mirrors._GITHUB,407,'proxy',{},None),io.BytesIO(self.data)]
        self.run_fetch(URLError(ssl.SSLCertVerificationError('unable to get local issuer certificate')))
        self.assertEqual([c.args[1] for c in self.native.call_args_list],[False,True])
        self.assertIn('直连',self.log[-1])

    def test_identity_and_revocation_errors_fail_closed(self):
        for code, reason in [(62,'Hostname mismatch'),(23,'certificate revoked')]:
            exc = ssl.SSLCertVerificationError(reason)
            exc.verify_code = code
            with self.assertRaises(mirrors.MirrorError):
                self.run_fetch(URLError(exc))
        self.native.assert_not_called()
        self.roots.assert_not_called()

    def test_native_rejection_never_falls_back_after_bad_response(self):
        for bad in [io.BytesIO(self.data+b'!'),HTTPError(mirrors._GITHUB,302,'unsafe',{},None)]:
            self.native.side_effect = [bad]
            with self.assertRaises(mirrors.MirrorError):
                self.run_fetch(URLError(ssl.SSLCertVerificationError('certificate has expired')))
        self.assertTrue(any('SHA-256' in x for x in self.log))
        self.roots.assert_not_called()

    def test_secondary_root_download_still_checks_every_member(self):
        data = fixture(self,alter=lambda files:files.update({'unicorn.dll':b'invalid'}))
        self.native.side_effect = ssl.SSLCertVerificationError('unable to get local issuer certificate')
        self.roots.side_effect = [io.BytesIO(data)]
        with self.assertRaises(mirrors.MirrorError):
            self.run_fetch(ssl.SSLCertVerificationError('certificate has expired'))
        self.assertIn('文件 SHA-256',self.log[-1])

    def test_cancel_before_native_request(self):
        def cancel_then_error(*_):
            self.cancel.set()
            raise ssl.SSLCertVerificationError('certificate has expired')
        with patch.object(mirrors,'_open',side_effect=cancel_then_error),self.assertRaises(InterruptedError):
            mirrors.fetch(lambda *_:None,self.cancel,self.log)
        self.native.assert_not_called()

    def test_windows_root_context_restricts_trust(self):
        from unittest import SkipTest
        if not hasattr(ssl,'enum_certificates'):
            raise SkipTest('Windows certificate store required')
        ctx = mirrors._root_context()
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode,ssl.CERT_REQUIRED)
        roots = {b for b,typ,trust in ssl.enum_certificates('ROOT')
                 if typ=='x509_asn' and (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust)}
        stored = set(ctx.get_ca_certs(binary_form=True))
        self.assertTrue(stored)
        self.assertTrue(stored <= roots)
        self.assertTrue(stored <= set(ssl.create_default_context().get_ca_certs(binary_form=True)))
        with patch.object(ssl,'enum_certificates',return_value=[]), self.assertRaises(ssl.SSLError):
            mirrors._root_context()

    def test_http_proxy_authentication_failure_and_refused_port(self):
        for error in (HTTPError(mirrors._GITHUB,407,'auth required',{},None),
                      URLError(ConnectionRefusedError())):
            with self.subTest(error=error):
                self.log.clear()
                self.run_fetch(error,io.BytesIO(self.data))
                self.assertEqual([call.args[1] for call in self.request.call_args_list],[False,True])
                self.assertIn('直连',self.log[-1])

    def test_redirects_limited_to_https_release_hosts_and_socket_timeout(self):
        def redirect(url):
            return mirrors._ReleaseRedirect().redirect_request(
                Request(mirrors._GITHUB),None,302,'redirect',{},url)
        signed = 'https://release-assets.githubusercontent.com/asset?token=signature'
        self.assertEqual(redirect(signed).full_url,signed)
        for bad in ('http://github.com/object','https://example.invalid/',
                    'https://github.com.example.invalid/test','https://user@github.com/download'):
            self.assertIsNone(redirect(bad))
        conn = mirrors._Connection('example.invalid')
        conn.sock = Mock()
        with patch.object(mirrors.HTTPSConnection,'connect'):
            conn.connect()
        conn.sock.settimeout.assert_called_once_with(15)

    def test_cancel_during_download_does_not_try_backup(self):
        with patch.object(mirrors,'_open',return_value=io.BytesIO(self.data)) as request:
            with self.assertRaises(InterruptedError):
                mirrors.fetch(lambda *_:self.cancel.set(),self.cancel,self.log)
        request.assert_called_once()
        self.assertFalse(self.log)

    def test_incomplete_or_oversized_responses_rejected(self):
        for length,reason in ((len(self.data)+1,'完整'),(offline.MAX_PACK+1,'大小')):
            self.log.clear()
            stream=io.BytesIO(self.data)
            stream.headers={'Content-Length':str(length)}
            with self.assertRaises(mirrors.MirrorError):
                self.run_fetch(stream)
            self.assertIn(reason,self.log[0])
