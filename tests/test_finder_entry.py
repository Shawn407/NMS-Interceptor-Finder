import contextlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

from src.main import serve


class Entry(unittest.TestCase):
    def test_routes_and_isolation(self):
        calls = []

        def dispatch(payload):
            calls.append(payload)
            if payload['action'] == 'bad':
                raise ValueError('选项不兼容')
            if payload['action'] == 'fail':
                raise OSError('private directory')
            return {'done': True}

        with serve(lambda _: None) as server:
            server.dispatch = dispatch

            def request(method, path, data=None, **headers):
                with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=5)) as c:
                    c.request(method, path, body=data, headers=headers)
                    with c.getresponse() as r:
                        self.assertIsNone(r.getheader('Access-Control-Allow-Origin'))
                        return r.status, r.read()

            self.assertIn(server.token.encode(), request('GET', '/')[1])
            for asset in ('/style.css', '/app.js'):
                self.assertEqual(request('GET', asset)[0], 200)
            for path in ('//app.js', '/app.js?file=.', '/api', '/index.html'):
                self.assertEqual(request('GET', path)[0], 404)
            headers = {'Content-Type': 'application/json', 'X-Token': server.token,
                       'Origin': f'http://127.0.0.1:{server.server_port}'}
            body = b'{"action":"read"}'
            for changes in ({'Host':'other'}, {'Origin':'https://example.com'},
                            {'X-Token':'other'}, {'Content-Type':'text/plain'}):
                self.assertGreaterEqual(request('POST', '/api', body, **(headers | changes))[0], 400)
            oversized = headers | {'Content-Length': '1048577'}
            self.assertEqual(request('POST', '/api', b'', **oversized)[0], 413)
            for invalid in (b'{}', b'[1]', b'{"action":1}', b'\xff', b'{'):
                self.assertGreaterEqual(request('POST', '/api', invalid, **headers)[0], 400)
            self.assertFalse(calls)
            status, response = request('POST', '/api', body, **headers)
            self.assertEqual((status, json.loads(response)), (200, {'done': True}))
            status, response = request('POST', '/api', b'{"action":"bad"}', **headers)
            self.assertEqual((status, json.loads(response)), (400, {'error': '选项不兼容'}))
            status, response = request('POST', '/api', b'{"action":"fail"}', **headers)
            self.assertEqual(status, 500)
            self.assertNotIn(b'private', response)
            token = server.token
        with serve(lambda _: None) as server:
            self.assertNotEqual(token, server.token)

    def test_loopback(self):
        for _ in range(2):
            opened = []
            with serve(opened.append) as server:
                host, port = server.server_address
                self.assertEqual(host, '127.0.0.1')
                self.assertEqual(opened, [f'http://127.0.0.1:{port}/'])
                for method, path, headers in [('GET','/',{'Host':'other'}),
                                              ('GET','/../src/main.py',{}),
                                              ('GET','/%2e%2e/',{}), ('POST','/',{}),
                                              ('DELETE','/',{}), ('GET','/unknown',{})]:
                    c = http.client.HTTPConnection(host, port, timeout=3)
                    c.request(method, path, headers=headers)
                    with c.getresponse() as r:
                        self.assertGreaterEqual(r.status,400)
                        self.assertNotIn(str(Path.cwd()).encode(), r.read())
                    c.close()
            self.assertFalse(server.worker.is_alive())
            with socket.socket() as probe:
                probe.settimeout(.1)
                self.assertNotEqual(probe.connect_ex((host,port)),0)

    def test_isolation(self):
        code = """
import sys, os, http.client, webbrowser
from pathlib import Path
root = Path.cwd()
allowed = (root/'src',root/'examples',Path(sys.base_prefix))
def guard(event,args):
    if event in ('open','os.listdir','os.scandir','os.mkdir','os.remove') and args and isinstance(args[0],str):
        p=Path(args[0]).absolute()
        assert any(p.is_relative_to(a) for a in allowed), (event,p)
    if event in ('socket.connect','socket.bind','socket.getaddrinfo'):
        assert (args[0] if event=='socket.getaddrinfo' else args[1][0])=='127.0.0.1'
    assert event not in ('subprocess.Popen','os.startfile')
sys.addaudithook(guard)
urls=[]
webbrowser.open=urls.append
from src.main import serve
assert not urls
with serve() as s:
    c=http.client.HTTPConnection(*s.server_address, timeout=5)
    c.request('GET','/')
    r=c.getresponse()
    html=r.read().decode()
    assert r.status==200 and '无人深空拦截机寻找器' in html and '离线' in html and 'https://' not in html
    assert urls == ['http://127.0.0.1:%d/' % s.server_port]
"""
        import shutil
        with tempfile.TemporaryDirectory() as d:
            for folder in ('src','examples'):
                shutil.copytree(folder, Path(d,folder))
            env = dict(os.environ, APPDATA=d+'/denied',LOCALAPPDATA=d+'/denied')
            subprocess.run([sys.executable,'-B','-S','-c',code],cwd=d,env=env,check=True,timeout=10)
