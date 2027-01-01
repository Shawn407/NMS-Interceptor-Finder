"""Opt-in clean-room check of a trusted, locally built Windows ZIP.

    python -B -X utf8 -m tests.test_first_launch [archive.zip] [--open-link]

Installs the engine over HTTPS into a disposable profile. The optional flag
opens the repository once in the system browser. No system settings change.
"""
import argparse
import re
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import SkipTest
from zipfile import ZipFile

from scripts.package import NAME, VERSION
from src.adapters.installation import find_game
from src.adapters.offline import EXE, VERSION as CLI_VERSION, verified_executable
from tests.live import browser_api, optional_cli, release_packages
from tests.test_cards import _lucky
from tests.test_editor import until
from tests.test_exe import Family, attach, close_window, wait


PROJECT = 'https://github.com/Shawn407/NMS-Interceptor-Finder'


def choose_folder(service, folder, *, component=False):
    """Drive only the isolated test reader's native picker, without using the clipboard."""
    from ctypes import wintypes as wt
    import ctypes as ct
    ui = ct.WinDLL('user32', use_last_error=True)
    callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    ui.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
    ui.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
    ui.GetDlgCtrlID.argtypes = [wt.HWND]
    ui.EnumWindows.argtypes = [callback, wt.LPARAM]
    ui.EnumChildWindows.argtypes = [wt.HWND, callback, wt.LPARAM]
    ui.IsWindowVisible.argtypes = [wt.HWND]
    ui.IsWindowEnabled.argtypes = [wt.HWND]
    ui.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT,
                                       wt.UINT, ct.POINTER(ct.c_size_t)]

    def owned(hwnd):
        pid = wt.DWORD()
        ui.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        return pid.value == service.pid and service.is_running()

    def controls(parent=None):
        result = []
        @callback
        def visit(hwnd, _):
            if owned(hwnd) and ui.IsWindowVisible(hwnd):
                name = ct.create_unicode_buffer(128)
                ui.GetClassNameW(hwnd, name, len(name))
                result.append((hwnd, name.value.lower(), ui.GetDlgCtrlID(hwnd)))
            return True
        if parent:
            ui.EnumChildWindows(parent, visit, 0)
        else:
            ui.EnumWindows(visit, 0)
        return result

    def find():
        for dialog, cls, _ in controls():
            if cls != '#32770':
                continue
            children = controls(dialog)
            edits = [h for h, name, _ in children if name == 'edit']
            ok = [h for h, name, number in children if name == 'button' and number == 1]
            if component:
                title = ct.create_unicode_buffer(128)
                ui.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
                ui.GetWindowTextW(dialog, title, len(title))
                if title.value != '导入离线组件包':
                    continue
                fields = [h for h, name, number in children if name == 'edit' and number in (1001,1152)]
                if fields:
                    edits = fields
            if (len(edits) == len(ok) == 1 and
                    (component or any(name == 'systreeview32' for _, name, _ in children))):
                return edits[0], ok[0]
    edit, button = wait(find, 20, '未找到测试进程的 Windows 选择框')
    path = ct.create_unicode_buffer(str(folder))
    result = ct.c_size_t()
    assert owned(edit)
    assert ui.SendMessageTimeoutW(edit, 0x0C, 0, ct.addressof(path), 2, 6000, ct.byref(result))
    assert result.value
    wait(lambda: owned(button) and ui.IsWindowEnabled(button), 10, '目标不可选')
    assert ui.SendMessageTimeoutW(button, 0xF5, 0, 0, 2, 6000, ct.byref(result))
    print('Windows 组件选择框已确认' if component else 'Windows 文件夹选择框已确认', flush=True)


def extract(archive, folder):
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        for info in bundle.infolist():
            target = (folder / info.filename).resolve()
            assert target.is_relative_to(folder)
            assert target.suffix.lower() not in {
                '.whl', '.pak', '.mbin', '.dds', '.sqlite', '.db', '.gltf', '.glb',
            }
            assert not any(x in info.filename.lower() for x in ('unicorn','nms-engine-cli.exe','__pycache__'))
            if info.filename.endswith('.py'):
                content=bundle.read(info)
                assert not re.search(rb'(?m)^\s*(?:from|import)\s+unicorn\b',content),info.filename
        bundle.extractall(folder)
    exe, = folder.glob('*/' + NAME + '.exe')
    service = exe.parent / 'runtime/python.exe'
    assert service.is_file()
    assert 'NMS_FINDER_TEST_DATA' in (service.parent / 'src/main.py').read_text('utf8')
    return exe, service


def environment(local, roaming, profile, data, first):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('PYTHON', 'VIRTUAL_ENV', 'CONDA', 'NMS_', 'WEBVIEW2_'))}
    system = Path(env['SYSTEMROOT'])
    env.update(PATH=os.pathsep.join(map(str, (system / 'System32', system))),
               LOCALAPPDATA=str(local), APPDATA=str(roaming),
               WEBVIEW2_USER_DATA_FOLDER=str(profile), NMS_FINDER_TEST_DATA=str(data),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=(
                   '--remote-debugging-address=127.0.0.1 --remote-debugging-port=0'))
    if first:
        env['NMS_GAME_DIR'] = str(local / 'missing-game')
    return env


def setup(page, family, game, settings):
    page.wait_for_selector('#setupChoose', timeout=30000)
    state = page.evaluate("api('setupStatus')")
    assert state['available'] and not any(state[k] for k in ('engine', 'game', 'ready', 'busy')), state
    page.click('#setupChoose')
    choose_folder(family.service, game)
    # Choosing a game now activates the workshop before the CLI is installed.
    # Wait for the new document to avoid racing its scheduled reload.
    for _ in range(450):
        try:
            if page.evaluate("typeof init!=='undefined' && init?.setup?.resources "
                             "&& init.source?.modelReady && !init.setup.busy"):
                break
        except Exception as exc:
            if 'Execution context was destroyed' not in str(exc):
                raise
        page.wait_for_timeout(100)
    else:
        raise AssertionError('选择游戏后工坊未就绪')
    assert Path(json.loads(settings.read_bytes())['gameDirectory']) == game
    page.click('#searchTab')
    page.wait_for_selector('#setupInstall', timeout=10000)
    start = monotonic()
    page.click('#setupInstall')
    progress = []
    while monotonic()-start < 420:
        page.wait_for_timeout(220)
        try:
            state = page.evaluate("typeof api==='function' ? api('setupStatus') : null")
        except Exception as exc:
            if 'Execution context was destroyed' in str(exc):
                continue
            raise
        if state is None:
            continue
        if state['failed']:
            raise AssertionError((state['message'], state.get('diagnostics')))
        if state['ready']:
            break
        if state['busy']:
            pct, message = state['progress'], state['message']
            assert 0 <= pct <= 100 and message
            if not progress or progress[-1] != pct:
                progress.append(pct)
                if len(progress)==1 or pct>=90 or pct//10!=progress[-2]//10:
                    print('配置', pct, message, flush=True)
        family.active()
    else:
        raise AssertionError(('等待安装超时', state))
    assert progress == sorted(progress), progress
    print('引擎安装完成', round(monotonic()-start, 2), 's', flush=True)
    print('下载详情', state['diagnostics'], flush=True)
    assert len([s for s in state['diagnostics'] if '校验通过' in s]) == 1


def check_ready(page, engine, family):
    # The status response can arrive before the scheduled page reload.
    # Check the visible workbench rather than a hidden canvas in another tab.
    page.wait_for_selector('.badge.ready', timeout=45000)
    page.wait_for_selector('#setupPanel', state='hidden', timeout=12000)
    page.click('#work')
    try:
        until(page,"init.source.status==='ready' && init.source.glyphsReady "
                   "&& init.source.modelReady && scene.mesh?.batches?.length>0 "
                   "&& scene.ids?.some(Boolean)", 45)
    except AssertionError:
        print(page.evaluate("""({status:init.source.status, glyphs:init.source.glyphsReady,
              model:init.source.modelReady, batches:scene.mesh?.batches?.length,
              visible:scene.ids?.some(Boolean), tab:document.querySelector('nav .active')?.id})"""))
        raise
    status = page.evaluate("api('setupStatus')")
    assert status['ready'] and status['game'] and status['engine'] and not status['busy'], status
    assert status['version'] == VERSION and status['repository'] == PROJECT
    assert verified_executable(engine) == engine / EXE
    processes = family.active()
    for proc in processes:
        path = Path(proc.exe())
        if path.name.lower() == 'python.exe':
            assert path == Path(family.service.exe()), path.name
        if path.name.lower() == EXE:
            assert path == engine / EXE
    print('原生模型、符文、独立引擎和已保存目录可用', flush=True)


def check_link(page):
    current = page.url
    link = page.locator('#openGithub')
    assert PROJECT in link.get_attribute('title') and VERSION in link.get_attribute('title')
    assert link.locator('img').evaluate('img => img.complete && img.naturalWidth === 98')
    with page.expect_response(lambda r: r.url.endswith('/api') and r.request.method == 'POST'
                              and r.request.post_data_json['action'] == 'openGithub') as event:
        page.click('#openGithub')
    assert event.value.json()['opened'] is True
    page.wait_for_timeout(800)
    assert page.url == current and page.evaluate("api('setupStatus').then(s=>s.ready)")
    print('已请求系统浏览器打开', PROJECT, '应用仍在原页面', flush=True)


def check(archive, open_link):
    if not archive.is_file() or os.name != 'nt':
        raise SkipTest('需要 Windows 和本机构建的桌面压缩包')
    try:
        import psutil
    except ImportError:
        raise SkipTest('需要 psutil') from None
    game = find_game()
    if not game:
        raise SkipTest('需要本机已安装的游戏或设置 NMS_GAME_DIR')
    sync_playwright = browser_api()
    with TemporaryDirectory(prefix='Finder-Setup-') as tmp, sync_playwright() as pw:
        root = Path(tmp).resolve()
        exe, runtime = extract(archive, root / '完整解压 示例')
        local, roaming = root / 'Local', root / 'Roaming'
        local.mkdir()
        roaming.mkdir()
        settings = local / 'NMS-Interceptor-Finder-Public/settings.json'
        engine = local / 'NMS-Engine-CLI' / CLI_VERSION
        for first in (True, False):
            with TemporaryDirectory(prefix='Finder-EXE-') as name:
                data = Path(name).resolve()
                profile = root / ('first' if first else 'reopen')
                env = environment(local, roaming, profile, data, first)
                launcher = psutil.Popen([str(exe)], cwd=exe.parent, env=env)
                family = None
                try:
                    family = Family(launcher, runtime)
                    page = attach(pw, profile, family)
                    errors = []
                    page.on('pageerror', lambda err: errors.append(str(err)))
                    assert (data / 'projects').is_dir() and not list((data / 'projects').iterdir())
                    if first:
                        assert not engine.exists() and not settings.exists()
                        setup(page, family, game, settings)
                        installed = (engine / EXE).stat().st_mtime_ns
                    check_ready(page, engine, family)
                    if not first:
                        assert (engine / EXE).stat().st_mtime_ns == installed
                        assert Path(json.loads(settings.read_bytes())['gameDirectory']) == game
                        page.click('#searchTab')
                        until(page, "!$('lucky').disabled", 40)
                        _lucky(page, '#lucky')
                        page.click('#archiveClose')
                        if open_link:
                            check_link(page)
                    assert not errors, errors
                finally:
                    if family:
                        family.shutdown()
                    elif launcher.is_running():
                        close_window(launcher.pid)
                        launcher.wait(20)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='解压后测试首次配置、激活和再次启动')
    parser.add_argument('archive', nargs='?', type=Path, default=release_packages()[0])
    parser.add_argument('--open-link', action='store_true', help='另点一次 GitHub 按钮并打开系统浏览器')
    args = parser.parse_args()
    optional_cli(check, args.archive, args.open_link)
