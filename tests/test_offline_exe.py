"""Opt-in cold desktop checks with outbound networking denied to the installer.

    python -B -X utf8 -m tests.test_offline_exe

Each scenario uses a fresh copy. The shipped EXE, installer, embedded runtime,
workshop modules and both release archives are unchanged. No system proxy or firewall edits.
"""
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import SkipTest
from zipfile import ZipFile

from src.adapters.installation import find_game
from src.adapters.offline import PACK_NAME, VERSION as CLI_VERSION, EXE
from tests.live import browser_api, optional_cli, release_packages
from tests.test_editor import until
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
        engine = local / 'NMS-Engine-CLI' / CLI_VERSION
        exe, runtime = extract(main, root / '解压')
        with (runtime.parent / 'src/__init__.py').open('x', encoding='utf8') as file:
            file.write(_ISOLATE)
        env = environment(local, roaming, profile, Path(data).resolve(), False)
        env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] += (
            ' --disable-background-networking --host-resolver-rules="MAP * ~NOTFOUND,EXCLUDE 127.0.0.1"')
        if method in ('auto','child'):
            folder = exe.parent if method=='auto' else exe.parent/'offline_engine'
            folder.mkdir(exist_ok=True)
            shutil.copyfile(pack, folder / pack.name)
        if method=='failure':
            # Old environment overrides must not divert requests away from GitHub.
            env['NMS_ENGINE_MIRRORS'] = ';'.join(
                f'https://{host}/test/{PACK_NAME}' for host in ('gitee.com','gitcode.com'))
        env['NMS_GAME_DIR'] = str(find_game())
        assert not engine.exists() and 'NMS_ENGINE_DIR' not in env
        start = monotonic()
        launcher = psutil.Popen([str(exe)], cwd=exe.parent, env=env)
        family = page = None
        try:
            family = Family(launcher, runtime)
            page = attach(pw, profile, family)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            assert (local / 'isolated').is_file()
            if method not in ('auto','child'):
                page.wait_for_selector('#tree button', timeout=30000)
                until(page, 'init.source.modelReady && init.source.glyphsReady '
                      '&& scene.mesh?.batches?.length>0 && scene.ids?.some(Boolean)',45)
                assert not engine.exists() and not page.is_visible('#setupPanel')
                if method=='workshop':
                    page.click('#steps [data-step="7"]')
                    page.click('#projectSave')
                    page.wait_for_selector('#draftState:has-text("已保存")')
                    page.click('#projectsTab')
                    page.wait_for_selector('.editBlueprint')
                    page.click('#libraryTab')
                    assert not page.is_visible('#setupPanel')
                    page.click('#scTab')
                    page.wait_for_selector('#setupInstall')
                    page.click('#work')
                    page.wait_for_selector('#setupPanel', state='hidden')
                    assert not engine.exists() and not (local/'denied').exists()
                    assert not any(p.name().lower()==EXE for p in family.active())
                    assert not errors, errors
                    print('无引擎 · 原生模型、符文、保存蓝图与收藏夹可用，定位时提示配置，联网尝试 0 次',flush=True)
                    return
                page.click('#searchTab')
                page.wait_for_selector('#setupImport', timeout=30000)
                if method == 'failure':
                    page.click('#setupInstall')
                    page.wait_for_selector('#setupDialog[open]', timeout=30000)
                    state = page.evaluate("api('setupStatus')")
                    assert state['failed'] and not state['engine'] and not engine.exists()
                    summary = '\n'.join(state['diagnostics'])
                    assert all(name in summary for name in ('直连','GitHub')),summary
                    assert not any(name in summary for name in ('Gitee','GitCode'))
                    assert '1136223291' in page.inner_text('#setupInstructions')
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
                choose_folder(family.service, pack, component=True)
            check_ready(page, engine, family)
            elapsed = monotonic() - start
            state = page.evaluate("api('setupStatus')")
            assert not errors and not state['diagnostics'] and not state.get('missing'), (errors, state)
            if method == 'failure':
                assert (local/'denied').read_bytes() == before
            else:
                assert not (local/'denied').exists()
            assert not list(local.rglob('.finder-*'))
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
    main, pack = release_packages()
    if not main.is_file() or not pack.is_file() or not find_game():
        raise SkipTest('需要桌面包、独立组件包和本机兼容游戏。')
    with browser_api()() as pw:
        for method in methods or ('workshop', 'manual', 'auto', 'child', 'failure'):
            _cold(pw, psutil, method, main, pack)


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser = ArgumentParser()
    parser.add_argument('scenario', nargs='*', help='workshop / manual / auto / child / failure')
    args = parser.parse_args()
    for name in args.scenario:
        if name not in ('workshop','manual','auto','child','failure'):
            parser.error('未知冷启动场景')
    optional_cli(check,*args.scenario)
