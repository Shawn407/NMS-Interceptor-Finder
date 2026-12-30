"""Loopback-only checks. Synthetic PNGs never leave the temporary test session."""
from hashlib import sha256
import http.client
import os
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
import zlib

from src.adapters.source import Source
from src.main import serve
from tests.test_native import Mini


HEX = '0123456789ABCDEF'
NAMES = '日落 飞鸟 面孔 长颈龙 日食 气球 帆船 甲虫 蜻蜓 星系 方块 鱼 帐篷 火箭 树 阿特拉斯'.split()


# Visually checked silhouettes in game order on build 89581640-1796725434-97.
# Independently pin the decoded masks, including 7 (beetle) and 8 (dragonfly).
MASK_HASH = {
    '0': 'j9WzUDkhVmvM2Pc3K/ToWy3B8Ej7G6arksxy6AGiOLs=',  # 日落
    '1': 'D66Qmh59fZj1csa2Oa6fpfgYX7ABCxmazBQbq+3W+hc=',  # 飞鸟
    '2': 'm6XKfeEHCzdMKJZj2UGqQIBPcBfO2toyE3cEmHVrq/4=',  # 面孔
    '3': 'IRTp8ODBGgwkaolEm7rpStyZR7WbIdftvxgTUXD5t+c=',  # 长颈龙
    '4': 'pQYg9zkgdIVcFD7k34OhZ2kFbC1hon7OSK8akqRjfuo=',  # 日食
    '5': 'cXkw2S4H0jfQaamZUQKpgwG0hv22awtex+s2y+FT3IQ=',  # 气球
    '6': '55y1FtRlEzh1hff/ZOyefxRnc3bDUrZayA4egYTLLz0=',  # 帆船
    '7': 'WZg/hXvmK26iIPM1zJ6DQOS6OoiQThUnxLMXqJnAmb4=',  # 甲虫
    '8': 'EknkB/+H78dPwQ3NKrj0DlkK5VcaJ8bN4zTRekklWJ8=',  # 蜻蜓
    '9': 'NluzfwgToOWKaUuG6Rl4DArO7VStCpsl8+zASZFQeMo=',  # 星系
    'A': 'lqrTg0rB0JpVf8hIlYh+wYpYkuavWJD+tTkw9H55v8E=',  # 方块
    'B': 'ThxyDRezBxJFeLK/jyXGGw9JBOYVLyd3aG+JFbfRCkg=',  # 鱼
    'C': 'eVo5wDf4yCFXWsnmxE5vuY9ydootzDsMWT3aruYB0xQ=',  # 帐篷
    'D': '/UbwN/CzdJmNuYp3OJm1PstwQUTDHR5PWwpxkRTMvw4=',  # 火箭
    'E': 'oJhqlk5nkzX4AukCRJwQL+SgPFb30H4gBF2E4/MSasU=',  # 树
    'F': '3W1WHCJzznscIbn3TstYSqNiLvTTbanzF5TS61ZC+UY=',  # 阿特拉斯
}


def synthetic_png(index):
    def chunk(name, data):
        return pack('>I', len(data)) + name + data + pack('>I', zlib.crc32(name + data))
    header = pack('>IIBBBBB', 16, 16, 8, 6, 0, 0, 0)
    scan = b'\0' + bytes([index * 16, 120, 80, 255]) * 16
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(scan * 16)) + chunk(b'IEND', b''))


def synthetic_source():
    model = Mini()
    model.glyphs = {key: synthetic_png(i) for i, key in enumerate(HEX)}
    return Source(approved=True, resources=model.build, model=model)


def request(server, path, *, method='GET', token=True, headers=()):
    connection = http.client.HTTPConnection(*server.server_address, timeout=5)
    try:
        connection.putrequest(method, path)
        if token:
            connection.putheader('X-Token', server.token)
        for key, value in headers:
            connection.putheader(key, value)
        connection.endheaders()
        with connection.getresponse() as r:
            return r.status, r.headers, r.read()
    finally:
        connection.close()


class Glyphs(unittest.TestCase):
    def test_reader_does_not_wait_on_desktop_control_pipe(self):
        import base64
        import json
        import subprocess
        from unittest.mock import patch
        from src.adapters.glyphs import load
        icons = synthetic_source().model.glyphs
        data = {c: base64.b64encode(data).decode('ascii') for c, data in icons.items()}
        with patch('src.adapters.installation.find_game', return_value=Path.cwd()), \
             patch('subprocess.run') as child:
            child.return_value.stdout = json.dumps(data).encode()
            self.assertEqual(load(Path.cwd(), 'python.exe'), icons)
            self.assertEqual(child.call_args.kwargs.get('stdin'), subprocess.DEVNULL)

    def test_all_codes(self):
        source = synthetic_source()
        with TemporaryDirectory() as tmp, serve(lambda _: None, tmp, source) as server:
            for code in HEX:
                status, headers, body = request(server, '/glyph/' + code)
                self.assertEqual(status, 200)
                self.assertEqual(body, source.model.glyphs[code])
                self.assertEqual(headers.get_content_type(), 'image/png')
                self.assertEqual(headers['Cache-Control'], 'no-store')
                self.assertEqual(headers['Cross-Origin-Resource-Policy'], 'same-origin')
                self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
                self.assertIn("default-src 'none'", headers['Content-Security-Policy'])
            self.assertTrue(source.info()['glyphsReady'])
            self.assertEqual(request(server, '/glyph/F', headers=[('Origin', 'http://' + server.host)])[0], 200)

    def test_scope(self):
        with TemporaryDirectory() as tmp, serve(lambda _: None, tmp, synthetic_source()) as server:
            for code in ('', '00', 'f', 'G', '0/', 'A?x', '%41', 'A.png', '../0', '0%00', '\\0'):
                with self.subTest(code=code):
                    self.assertEqual(request(server, '/glyph/' + code)[0], 404)
            self.assertEqual(request(server, '/glyph/0', method='POST')[0], 404)
            self.assertEqual(request(server, '/glyph/0', token=False)[0], 403)
            for key, value in [('Host', 'other'), ('Origin', 'http://127.0.0.1:1'),
                               ('Origin', 'null'), ('X-Token', 'duplicate')]:
                self.assertEqual(request(server, '/glyph/0', headers=[(key, value)])[0], 403)
            self.assertEqual(request(server, '/glyph/0', token=False, headers=[('X-Token', 'wrong')])[0], 403)

    def test_unavailable(self):
        unapproved, stale, partial = (synthetic_source() for _ in range(3))
        unapproved.approved = False
        stale.resources = 'other-build'
        del partial.model.glyphs['F']
        for source in (Source(), unapproved, stale, partial):
            with TemporaryDirectory() as tmp, serve(lambda _: None, tmp, source) as server:
                self.assertFalse(source.info()['glyphsReady'])
                self.assertEqual(request(server, '/glyph/0')[0], 404)

    def test_image_boundary(self):
        source = synthetic_source()
        original = source.model.glyphs['F']
        for image in (b'', 'other', b'<svg/>', original + bytes(262144)):
            source.model.glyphs['F'] = image
            self.assertFalse(source.info()['glyphsReady'])
        source.model.glyphs['F'] = original
        source.model.glyphs['G'] = original
        self.assertFalse(source.info()['glyphsReady'])


def browser_check(real=False):
    """Explicit Edge check. Real assets require a verified installation."""
    from playwright.sync_api import sync_playwright
    if real:
        from tests.live import require_live
        source = require_live()
    else:
        source = synthetic_source()
    try:
        assert source.info()['glyphsReady'], '符文来源尚未就绪'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                _exercise(browser, source, real=real, offline=False)
                _exercise(browser, Source(), real=False, offline=True)
            finally:
                browser.close()
    finally:
        if real:
            for worker in (source.provider, source.model):
                if worker:
                    worker.close()


def _exercise(browser, source, *, real, offline):
    with TemporaryDirectory() as tmp, serve(lambda _: None, tmp, source) as server:
        p = browser.new_page()
        errors = []
        p.on('pageerror', lambda exc: errors.append(str(exc)))
        p.goto('http://' + server.host)
        # The app forbids dynamic eval. Poll through the automation API instead
        # of injecting a wait_for_function expression into the page.
        p.wait_for_selector('#tree button')
        assert p.evaluate('init.source.glyphsReady') is (not offline)
        for code in (HEX, '60A7997DFD2A', '326CCE544238'):
            p.evaluate("""code => {
                document.getElementById('checkGlyphs')?.remove()
                const strip=glyphs(code)
                strip.id='checkGlyphs'
                document.body.append(strip)
            }""", code)
            strip = p.locator('#checkGlyphs')
            cells = strip.locator('span[data-glyph]')
            assert cells.evaluate_all('list=>list.map(e=>e.dataset.glyph).join("")') == code
            titles = cells.evaluate_all('list=>list.map(e=>e.title)')
            assert all(NAMES[int(k, 16)] in title for k, title in zip(code, titles, strict=True)), titles
            if offline:
                assert strip.locator('img').count() == 0
                assert strip.locator('span[data-glyph] svg').count() == len(code)
                assert '示意' in (strip.inner_text() + (strip.get_attribute('title') or '') + ''.join(titles))
            else:
                loaded = """n=>{
                    const images=[...document.querySelectorAll('#checkGlyphs span[data-glyph] img')]
                    return images.length===n && images.every(i=>i.complete && i.naturalWidth && i.naturalHeight)
                }"""
                for _ in range(200):
                    if p.evaluate(loaded, len(code)):
                        break
                    p.wait_for_timeout(50)
                else:
                    raise AssertionError(('符文图片未完全加载', errors))
                # Compare digests in order. No real image data or screenshots
                # are returned to the test runner from the browser.
                digests = strip.locator('span[data-glyph] img').evaluate_all("""images=>
                    Promise.all(images.map(async img=>{
                        if(!img.src.startsWith('data:image/png;base64,'))return null
                        const bytes=Uint8Array.from(atob(img.src.split(',')[1]),c=>c.charCodeAt(0))
                        const digest=await crypto.subtle.digest('SHA-256',bytes)
                        return Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('')
                    }))""")
                images = source.glyphs()
                for i, k in enumerate(code):
                    assert digests[i] == sha256(images[k]).hexdigest(), (i, k)
                if real:
                    masks = strip.locator('img').evaluate_all("""images=>Promise.all(images.map(async image=>{
                            const canvas=document.createElement('canvas')
                            canvas.width=image.naturalWidth
                            canvas.height=image.naturalHeight
                            const ctx=canvas.getContext('2d')
                            ctx.drawImage(image,0,0)
                            const rgba=ctx.getImageData(0,0,canvas.width,canvas.height).data
                            const alpha=rgba.filter((_,index)=>index%4===3)
                            const hash=await crypto.subtle.digest('SHA-256',alpha)
                            return Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('')
                        }))""")
                    from base64 import b64encode
                    assert [b64encode(bytes.fromhex(h)).decode('ascii') for h in masks] == [MASK_HASH[k] for k in code], (code, titles)
                else:
                    # Each synthetic PNG has a unique red channel. A shifted mapping
                    # must fail even if the text and the image count still look right.
                    reds = strip.locator('img').evaluate_all("""images=>{
                        const canvas=document.createElement('canvas')
                        const ctx=canvas.getContext('2d')
                        return images.map(img=>{
                            ctx.drawImage(img,0,0)
                            return ctx.getImageData(0,0,1,1).data[0]
                        })
                    }""")
                    assert reds == [int(k, 16) * 16 for k in code]
        if not real and not offline:
            # Corrupt an image in transit after the source reported available.
            p.route('**/glyph/F', lambda route: route.fulfill(
                content_type='image/png', body=b'broken image'))
            p.reload()
            p.wait_for_selector('#tree button')
            p.evaluate("() => document.body.append(glyphs('0F'))")
            p.locator('span[data-glyph="F"] svg').wait_for(timeout=5000)
            assert p.locator('span[data-glyph="F"] img').count() == 0
            assert p.locator('span[data-glyph="0"] img').count() == 1
            assert p.get_by_text('离线示意', exact=True).is_visible()
        assert not errors, errors
        p.close()
