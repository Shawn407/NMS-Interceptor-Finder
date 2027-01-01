from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json
import secrets


STATIC = {
    '/github.svg': ('github.svg', 'image/svg+xml'),
    '/living.js': ('living.js', 'text/javascript'),
    '/living.css': ('living.css', 'text/css'),
    '/supercharge.js': ('supercharge.js', 'text/javascript'),
    '/supercharge.css': ('supercharge.css', 'text/css'),
    '/scene.js': ('../../renderer/scene.js', 'text/javascript'),
    '/geometry.js': ('../../renderer/geometry.js', 'text/javascript'),
    '/': ('index.html', 'text/html'),
    '/cards.js': ('cards.js', 'text/javascript'),
    '/cards.css': ('cards.css', 'text/css'),
    '/app.js': ('app.js', 'text/javascript'),
    '/style.css': ('style.css', 'text/css'),
}
CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
       "base-uri 'none'; form-action 'none'")


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *args):
        pass

    def send_error(self, code, *args, **kwargs):
        self.send_response(code)
        self.send_header('Content-Length','0')
        self.end_headers()

    def reply(self, status, body, mime='application/json'):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy', CSP)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Type', mime if mime=='image/png' else mime+';charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionError,TimeoutError):
            pass

    def do_GET(self):
        if self.headers.get_all('Host') != [self.server.host]:
            return self.send_error(403)
        path = self.requestline.split()[1]
        if len(path)==8 and path.startswith('/glyph/') and path[-1] in '0123456789ABCDEF':
            if (self.headers.get_all('X-Token')!=[self.server.token] or
                    self.headers.get_all('Origin',[]) not in ([],['http://'+self.server.host])):
                return self.send_error(403)
            source=getattr(self.server.dispatch,'source',None)
            body=source.glyphs().get(path[-1]) if source else None
            if not body:
                return self.send_error(404)
            return self.reply(200,body,'image/png')
        if path not in STATIC:
            return self.send_error(404)
        filename, mime = STATIC[path]
        try:
            body = (Path(__file__).with_name('static') / filename).read_bytes()
        except OSError:
            return self.send_error(500)
        if path == '/':
            body = body.replace(b'__TOKEN__', self.server.token.encode())
        self.reply(200, body, mime)

    def do_POST(self):
        if self.requestline.split()[1] != '/api':
            return self.send_error(404)
        if (self.headers.get_all('Host') != [self.server.host]
                or self.headers.get_all('Origin') != ['http://' + self.server.host]
                or self.headers.get_all('X-Token') != [self.server.token]):
            return self.reply(403, {'error': '会话已失效，请重新打开页面'})
        if self.headers.get_content_type() != 'application/json':
            return self.reply(415, {'error': '请求应为 JSON'})
        lengths = self.headers.get_all('Content-Length', [])
        if ('Transfer-Encoding' in self.headers or len(lengths) != 1
                or not lengths[0].isascii() or not lengths[0].isdigit()):
            return self.reply(400, {'error': '请求长度无效'})
        if len(lengths[0]) > 7 or int(lengths[0]) > 1_048_576:
            return self.reply(413, {'error': '请求超过 1 MiB'})
        try:
            payload = json.loads(self.rfile.read(int(lengths[0])).decode())
            if not isinstance(payload, dict) or not isinstance(payload.get('action'), str):
                raise ValueError
        except (ValueError, RecursionError, OSError):
            return self.reply(400, {'error': '请求格式不正确'})
        try:
            setup = getattr(self.server, 'configuration', None)
            if setup is not None and payload['action'] in setup.actions:
                result = setup(payload)
            else:
                if setup is not None and payload['action'] == 'init':
                    # Keep the catalogue and its activation revision in sync.
                    with setup.lock:
                        result = self.server.dispatch(payload)
                        result = dict(result, setup=setup.status())
                else:
                    result = self.server.dispatch(payload)
        except ValueError as exc:
            return self.reply(400, {'error': str(exc)})
        except Exception:
            return self.reply(500, {'error': '本机服务处理失败'})
        if payload['action'] in ('mesh','bioMesh'):
            result=json.dumps(result,allow_nan=False,separators=(',',':')).encode()
            if len(result)>32*1024*1024:
                return self.reply(413,{'error':'模型数据超过 32 MiB'})
        self.reply(200, result)


def create_server(dispatch=None):
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.host = f'127.0.0.1:{server.server_port}'
    server.token = secrets.token_urlsafe(32)
    server.dispatch = dispatch
    return server
