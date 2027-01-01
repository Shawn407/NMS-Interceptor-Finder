"""Opt-in cold desktop checks with outbound networking denied to the installer.

    python -B -X utf8 -m tests.test_offline_exe

Each scenario uses a fresh copy. The shipped EXE, installer, embedded runtime,
wheels and both release archives are unchanged. No system proxy or firewall edits.
"""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import SkipTest
from zipfile import ZipFile

from scripts.package import ARCHIVE, ROOT
from src.adapters.installation import find_game
from src.adapters.offline import PACK_NAME, specs
from tests.live import browser_api, optional_cli
from tests.test_exe import Family, attach, close_window
from tests.test_first_launch import check_ready, choose_folder, environment, extract


# An isolated namespace initializer for the disposable service process only.
# Reject both external resolution and external socket connections, including
# direct connections after proxy failure. Local WebView2 HTTP stays available.
_ISOLATE = """
import os, sys
from pathlib import Path
home = Path(os.environ['LOCALAPPDATA'])
def network_guard(event, args):
    if event in ('socket.connect', 'socket.sendto'):
        address = args[1][0]
    elif event in ('socket.getaddrinfo', 'socket.gethostbyname'):
        address = args[0]
    else:
        return
    if address not in ('localhost','127.0.0.1','::1',None):
        with (home/'denied').open('a') as log:
            print(event, file=log)
        raise ConnectionRefusedError('offline')
sys.addaudithook(network_guard)
(home/'isolated').touch()
"""


def _cold(pw, psutil, method, main, pack):
    with TemporaryDirectory(prefix='Finder-Offline-') as folder, TemporaryDirectory(prefix='Finder-EXE-') as data:
        root = Path(folder).resolve()
        local, roaming, profile = root / 'Local', root / 'Roaming', root / 'profile'
        local.mkdir()
        roaming.mkdir()
        engine = local / 'NMS-Interceptor-Finder-Engine'
        exe, runtime = extract(main, root / '解压')
        with (runtime.parent / 'src/__init__.py').open('x', encoding='utf8') as file:
            file.write(_ISOLATE)
        env = environment(local, roaming, profile, Path(data).resolve(), False)
        env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] += (
            ' --disable-background-networking --host-resolver-rules="MAP * ~NOTFOUND,EXCLUDE 127.0.0.1"')
        if method == 'auto':
            shutil.copyfile(pack, exe.parent / pack.name)
        if method == 'wheel':
            with ZipFile(pack) as z:
                for name in specs():
                    (root / name).write_bytes(z.read('wheels/' + name))
        assert not engine.exists() and 'NMS_GAME_DIR' not in env
        start = monotonic()
        launcher = psutil.Popen([str(exe)], cwd=exe.parent, env=env)
        family = page = None
        try:
            family = Family(launcher, runtime)
            page = attach(pw, profile, family)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            assert (local / 'isolated').is_file()
            if method != 'auto':
                page.wait_for_selector('#setupImport', timeout=30000)
                assert not engine.exists()
                if method == 'failure':
                    page.click('#setupInstall')
                    page.wait_for_selector('#setupDialog[open]', timeout=30000)
                    state = page.evaluate("api('setupStatus')")
                    assert state['failed'] and not state['engine'] and not engine.exists()
                    summary = '\n'.join(state['diagnostics'])
                    assert '直连' in summary and '清华' in summary and '官方' in summary
                    assert (local/'denied').is_file()
                    before = (local/'denied').read_bytes()
                    page.click('#setupDetails summary')
                    page.evaluate("""Object.defineProperty(navigator.clipboard, 'writeText',
                        {value: async s=>{window.report=s}})""")
                    page.click('#setupCopyError')
                    assert summary in page.evaluate('window.report')
                    print('全部源均被断网拦截，已复制诊断',summary,flush=True)
                    page.click('#setupDialogImport')
                else:
                    page.click('#setupImport')
                start = monotonic()
                choose_folder(family.service, root/name if method == 'wheel' else pack, component=True)
            check_ready(page, engine, family)
            elapsed = monotonic() - start
            state = page.evaluate("api('setupStatus')")
            assert not errors and not state['diagnostics'] and not state['missing'], (errors, state)
            if method == 'failure':
                assert (local/'denied').read_bytes() == before
            else:
                assert not (local/'denied').exists()
            assert not list(local.glob('.finder-*'))
            print(method, round(elapsed, 2), '秒，离线安装期间联网尝试 0 次', flush=True)
        except Exception:
            if page and not page.is_closed():
                print(page.inner_text('#setupPanel'), page.evaluate("api('setupStatus')"),flush=True)
            raise
        finally:
            if family:
                family.shutdown()
            elif launcher.is_running():
                close_window(launcher.pid)
                launcher.wait(20)


def check(*methods):
    import psutil
    main = ROOT / 'dist' / ARCHIVE
    pack = ROOT / 'dist/offline_pack' / PACK_NAME
    if not main.is_file() or not pack.is_file() or not find_game():
        raise SkipTest('需要桌面包、独立组件包和本机兼容游戏。')
    with browser_api()() as pw:
        for method in methods or ('manual', 'auto', 'wheel', 'failure'):
            _cold(pw, psutil, method, main, pack)


if __name__ == '__main__':
    optional_cli(check)
