"""WinHTTP contract checks. No live connections or changes to Windows settings."""
import ctypes as ct
import os
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from src.adapters import mirrors, offline, winhttp


class NativeErrors(TestCase):
    def test_only_chain_failures_can_switch_to_root_store(self):
        for code, flags in [(12038, 0), (12170, 0), (12179, 0), (12175, 0),
                            (12175, 1), (12175, 4), (12175, 0x10), (12175, 0x24)]:
            error = winhttp.NativeError(code, flags)
            self.assertFalse(mirrors._chain_error(error))
            self.assertFalse(error.network_error)
        for code, flags in [(12037, 0), (12045, 0), (12175, 0x20), (12175, 8)]:
            self.assertTrue(mirrors._chain_error(winhttp.NativeError(code, flags)))
        for code in (12002, 12007, 12029, 12030):
            self.assertTrue(winhttp.NativeError(code).network_error)


@skipUnless(os.name == 'nt', 'WinHTTP requires Windows')
class NativeRequest(TestCase):
    def setUp(self):
        self.api = Mock()
        self.api.open.return_value = 1
        self.api.connect.return_value = 2
        self.api.request.return_value = 3
        self.api.callback.return_value = None
        self.settings = []

        def option(handle, key, value, size):
            self.settings.append((key, ct.cast(value, ct.POINTER(ct.c_uint32))[0]))
            return True

        self.api.option.side_effect = option
        self.cancel = Event()
        self.enterContext(patch.object(winhttp, '_Api', return_value=self.api))

    def test_native_https_system_proxy_manual_redirect_and_direct(self):
        redirect = 'https://release-assets.githubusercontent.com/x?signature=q%2Bg%3D'
        for direct in (False, True):
            self.api.reset_mock()
            self.settings.clear()
            self.api.header.side_effect = ['302', redirect, '200', '10']
            with mirrors._native(offline.RELEASE_URL, direct, self.cancel) as response:
                self.assertEqual(response.headers['Content-Length'], '10')
            self.assertEqual(self.api.open.call_args.args[1], 1 if direct else 4)
            self.assertEqual(self.api.timeouts.call_args.args[1:], (8000,8000,15000,15000))
            self.assertEqual(self.settings, [(88, 0), (79, 1)] * 2)
            self.assertEqual([x.args[1] for x in self.api.connect.call_args_list],
                             ['github.com', 'release-assets.githubusercontent.com'])
            self.assertTrue(all(x.args[2] == 443 for x in self.api.connect.call_args_list))
            self.assertEqual(self.api.request.call_args.args[2], '/x?signature=q%2Bg%3D')
            self.assertTrue(all(x.args[-1] == 0x00800000 for x in self.api.request.call_args_list))
            self.assertEqual([x.args[0] for x in self.api.close.call_args_list],[3,2,3,2,1])

    def test_untrusted_redirect_is_never_requested(self):
        for location in ('http://release-assets.githubusercontent.com/asset',
                         'https://user:secret@release-assets.githubusercontent.com/x',
                         'https://github.com.invalid/file?signature=secret'):
            self.api.reset_mock()
            self.api.header.side_effect = ['302', location]
            with self.assertRaises(HTTPError) as problem:
                with mirrors._native(offline.RELEASE_URL, False, self.cancel):
                    self.fail('redirect reached body')
            self.api.send.assert_called_once()
            self.assertNotIn('secret', str(problem.exception))
            problem.exception.close()
            self.assertEqual(self.api.close.call_count, 3)

    def test_cancel_during_handshake_closes_all_handles(self):
        def send(*args):
            self.cancel.set()
            return True

        self.api.send.side_effect = send
        with self.assertRaises(InterruptedError):
            with mirrors._native(offline.RELEASE_URL, False, self.cancel):
                self.fail('request not cancelled')
        self.api.receive.assert_not_called()
        self.assertEqual(self.api.close.call_count, 3)

    def test_native_certificate_rejection_is_not_a_proxy_error(self):
        def register(handle, callback, mask, reserved):
            self.callback = callback

        def send(*args):
            flag = ct.c_uint32(4)
            self.callback(3, 0, 0x10000, ct.addressof(flag), 4)
            ct.set_last_error(12175)
            return False

        self.api.callback.side_effect = register
        self.api.send.side_effect = send
        with self.assertRaises(winhttp.NativeError) as problem:
            with mirrors._native(offline.RELEASE_URL, False, self.cancel):
                self.fail('untrusted certificate')
        self.assertEqual(problem.exception.flags, 4)
        self.assertEqual(problem.exception.code, 12175)
        self.assertFalse(problem.exception.chain_error)
        self.assertEqual(self.api.close.call_count, 3)
