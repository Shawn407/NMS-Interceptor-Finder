"""Opt-in release ZIP smoke test. Only the local reader is reused, data is disposable."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.package import ARCHIVE, NAME, ROOT, VERSION
from tests.live import desktop_tools, optional_cli
from tests.test_editor import until
from tests.test_exe import Family, attach, close_window
from tests.test_first_launch import environment, extract
from tests.test_guide_ui import guide_flow
from tests.test_onboarding_ui import about_flow
from tests.test_paint import overlay_flow
from tests.test_purple import PURPLE, verify_scan
from tests.test_sc_exe import launch, layout, observe, ready, status
from tests.test_sc_scan import DESTINATIONS
from src.supercharge.geometry import SHAPES


def destinations(page):
    page.click('#searchTab')
    for code, (name, seed, *_) in PURPLE.items():
        page.fill('#portal', code)
        page.click('#locate')
        until(page, f"$('located').textContent.includes('{seed}')", 60)
        message = page.inner_text('#located')
        assert '紫色星系' in message and name in message and '解锁' in message, message
        until(page, "document.querySelectorAll('#glyphs img').length===12")
    page.click('#scTab')
    for code, (name, *_) in PURPLE.items():
        page.fill('#scCode', code)
        ready(page, code, name)
        assert '紫色星系' in page.inner_text('#scPlanet')
        ticket = launch(page)
        until(page, "$('scStatus').textContent==='扫描完成' && !$('scStart').disabled", 90)
        packet = status(page, ticket)
        verify_scan(code, packet)
        assert page.locator('#scTabs [aria-selected=true]').get_attribute('data-shape') == 'trio'
        assert page.locator('#scResults .scCard').count() == packet['counts']['trio']
        assert page.locator('#scResults .scCard').first.locator('.scGrid i').count() == 30
        layout(page)
    for code, reason in [('242AFE942472', '紫色星系表'), ('2406FE942471', '水世界')]:
        page.fill('#scCode', code)
        until(page, f"$('scStart').disabled && $('scPlanet').textContent.includes('{reason}')", 45)
        assert page.locator('#scModel').is_hidden()


def dimensions(page):
    page.click('#scTab')
    assert page.input_value('#scGalaxy') == '0'
    values = page.locator('#scGalaxy option').evaluate_all('xs=>xs.map(x=>Number(x.value))')
    assert sorted(values) == list(range(256)) and values[:6] == [0, 1, 2, 9, 18, 255]
    for index, code, biome, anomaly, total, counts in DESTINATIONS:
        # Switching to Eissentam keeps the exact same portal text.
        page.select_option('#scGalaxy', str(index))
        if page.input_value('#scCode') != code:
            page.fill('#scCode', code)
        ready(page, code, biome)
        if anomaly:
            assert {1:'阿特拉斯星系',3:'黑洞星系'}[anomaly] in page.inner_text('#scPlanet')
        ticket = launch(page)
        until(page, "$('scStatus').textContent==='扫描完成' && !$('scStart').disabled", 90)
        data = status(page, ticket)
        assert data['state'] == 'done' and data['total'] == data['scanned'] == total
        assert data['galaxy'] == data['hit']['galaxy'] == index and data['hit']['biomeName'] == biome
        assert tuple(data['counts'][k] for k in SHAPES) == counts
        assert page.inner_text('#scAddress') == f'第 {index+1} 维 · {code}'
        assert page.locator('#scTabs b').all_text_contents() == list(map(str,counts))
        if index == 0 and anomaly == 1:
            assert page.locator('#scResults [data-shape=L]').count() == 6
            mark = page.locator('#scResults .scEmpty').first
            assert mark.inner_text() == '现场无船'
            mark.click()
            page.select_option('#scGalaxy','9')
            until(page, "$('scStart').disabled && $('scPlanet').textContent.includes('不是不谐')",45)
            assert not page.locator('#scResults .scCard').count()
            assert page.locator('#scModel').is_hidden()
            page.select_option('#scGalaxy','0')
            ready(page, code, biome)
            assert page.locator('#scResults [data-mark=empty]').count() == 1
        if index == 255:
            page.click('#scI')
            assert page.locator('#scResults [data-shape=I]').count() == 2
            assert '一字四联' in page.inner_text('#scResults')
        print('维度',index+1,code,biome,total,data['counts'],flush=True)
        layout(page)
    page.click('#scClear')
    page.select_option('#scGalaxy','0')


def titan(page):
    code = '141FFE942537'
    page.fill('#scCode', code)
    ready(page, code, '有毒')
    ticket = launch(page)
    until(page, "$('scStatus').textContent==='扫描完成' && !$('scStart').disabled", 210)
    packet = status(page, ticket)
    assert packet['state'] == 'done' and packet['total'] == packet['scanned'] == 28869
    print('巨型岩质星球', packet['total'], packet['counts'], packet['elapsed'], flush=True)
    assert packet['counts'] == dict(square=2, T=1, L=1, Z=3, I=0, trio=342)
    print('田字候选', [p for p in packet['items'] if p['type'] == 'square'], flush=True)
    page.click('#scTabs [data-shape=trio]')
    cards = page.locator('#scResults .scCard')
    assert cards.count() == 96
    page.click('#scResults .scMore')
    assert cards.count() == 192
    page.locator('#scResults .scChecked').first.click()
    assert page.locator('#scResults .scCard[data-mark=checked]').count() == 0
    page.check('#scNatural')
    assert not page.locator('#scResults .scCard:not([data-rank=S])').count()


def desktop_check(*, package=None, open_link=False):
    package = package or ROOT / 'dist' / (NAME + ' ' + VERSION)
    psutil, sync_playwright = desktop_tools(package)
    archive = package.parent / ARCHIVE
    with TemporaryDirectory(prefix='Finder-Player-') as home, TemporaryDirectory(prefix='Finder-EXE-') as data:
        root, data = Path(home).resolve(), Path(data).resolve()
        exe, runtime = extract(archive, root / '完整解压')
        profile = root / 'profile'
        env = environment(Path(os.environ['LOCALAPPDATA']), Path(os.environ['APPDATA']), profile, data, False)
        if os.environ.get('NMS_ENGINE_DIR'):
            env['NMS_ENGINE_DIR'] = os.environ['NMS_ENGINE_DIR']
        if os.environ.get('NMS_GAME_DIR'):
            env['NMS_GAME_DIR'] = os.environ['NMS_GAME_DIR']
        with sync_playwright() as pw:
            launcher = psutil.Popen([str(exe)], cwd=exe.parent, env=env)
            family = page = None
            try:
                family = Family(launcher, runtime)
                page = attach(pw, profile, family)
                errors = []
                observe(page, errors)
                assert (data / 'projects').is_dir() and not list((data / 'projects').iterdir())
                assert VERSION in page.title()
                assert VERSION in page.get_attribute('#openGithub', 'title')
                about_flow(page, open_link)
                print('免费声明、官方地址与弹窗关闭通过，系统浏览器跳转', '通过' if open_link else '未请求', flush=True)
                guide_flow(page)
                overlay_flow(page)
                destinations(page)
                dimensions(page)
                family.active()
                titan(page)
                assert not errors, errors
                assert not list(data.rglob('*.sqlite'))
            except Exception:
                if page and not page.is_closed():
                    print(page.inner_text('#scPlanet'), page.inner_text('#scStatus'), flush=True)
                raise
            finally:
                if family:
                    webviews = [p for p in launcher.children(recursive=True)
                                if p.name().lower() == 'msedgewebview2.exe']
                    family.shutdown()
                    _, left = psutil.wait_procs(webviews, timeout=8)
                    assert not left, left
                    print('WebView2 进程已全部退出', flush=True)
                elif launcher.is_running():
                    close_window(launcher.pid)
                    launcher.wait(20)


if __name__ == '__main__':
    optional_cli(desktop_check)
