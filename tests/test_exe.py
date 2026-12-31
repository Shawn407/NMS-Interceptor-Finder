"""Explicit WebView2 exercise on an actual release. Run from the project root.

    python -B -X utf8 -m tests.test_exe

Requires the local engine, Playwright, psutil and the packaged EXE.
"""
from collections import Counter
from contextlib import suppress
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import ctypes
import os
import re

from tests.test_cards import _lucky
from tests.test_editor import until


def wait(probe, timeout, message):
    end = monotonic() + timeout
    while monotonic() < end:
        result = probe()
        if result:
            return result
        sleep(.08)
    raise AssertionError(message)


def close_window(pid):
    """Send WM_CLOSE only to the top-level window of this launch."""
    from src.release import VERSION
    from ctypes import wintypes as wt

    callback = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    main = []

    @callback
    def visit(hwnd, _):
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            title = ctypes.create_unicode_buffer(128)
            user32.GetWindowTextW(hwnd, title, len(title))
            if title.value == 'Interceptor Finder v'+VERSION:
                main.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    assert len(main) == 1, (pid, main)
    assert user32.PostMessageW(main[0], 0x10, 0, 0)


class Family:
    """Retain creation-time-aware process identities across worker restarts."""
    def __init__(self, launcher, runtime):
        import psutil
        self.ps = psutil
        self.launcher = launcher
        self.service = wait(
            lambda: next((p for p in launcher.children() if Path(p.exe()) == runtime), None),
            15, 'embedded service missing')
        self.seen = {self.service: 'service'}

    def active(self):
        # The private virtualenv launcher may itself spawn a Python process.
        # Observe both. Only count direct map/system launchers as distinct workers.
        for p in self.service.children(recursive=True):
            if p not in self.seen:
                with suppress(self.ps.NoSuchProcess):
                    if p.name().lower() == 'conhost.exe':
                        continue
                    args = p.cmdline()
                    role = args[-1] if args and args[-1] in ('map', 'system', 'model') else 'other'
                    self.seen[p] = role
        return {p: role for p, role in self.seen.items() if p.is_running()}

    def stats(self):
        cpu = rss = 0
        roles = Counter()
        for p, role in self.active().items():
            with suppress(self.ps.NoSuchProcess):
                if p.ppid() == self.service.pid:
                    roles[role] += 1
                times = p.cpu_times()
                cpu += times.user + times.system
                rss += p.memory_info().rss
        return dict(roles), cpu, rss / 2**20

    def idle(self, label):
        start = monotonic()
        def probe():
            live = self.active()
            assert self.service in live
            return live if all(role in ('service', 'model') for role in live.values()) else None
        remaining = wait(probe, 10, label + ' still has active query workers')
        assert 'model' in remaining.values()
        print(label, 'workers released in', round(monotonic() - start, 3), 's', flush=True)

    def shutdown(self):
        self.active()
        webviews = []
        for p in self.launcher.children(recursive=True):
            with suppress(self.ps.NoSuchProcess):
                if p.name().lower() == 'msedgewebview2.exe':
                    webviews.append(p)
        start = monotonic()
        close_window(self.launcher.pid)
        assert self.launcher.wait(20) == 0
        _, alive = self.ps.wait_procs(list(self.seen), timeout=8)
        assert not alive, [(p.pid, self.seen[p]) for p in alive]
        print('WM_CLOSE', round(monotonic() - start, 3), 's,',
              len(self.seen), 'service tree PIDs observed, 0 left', flush=True)
        # Allow Chromium to release its own profile before the temporary cleanup.
        self.ps.wait_procs(webviews, timeout=8)


def owns_port(proc, port):
    return any(c.status == 'LISTEN' and c.laddr == ('127.0.0.1', port)
               for c in proc.net_connections(kind='tcp'))


def attach(pw, profile, family):
    # Chromium chooses its own local port and writes it in this fresh profile.
    # Check the owners of BOTH listeners before attaching or touching the page.
    def own_webview():
        for marker in profile.rglob('DevToolsActivePort'):
            with suppress(OSError, IndexError, ValueError, family.ps.NoSuchProcess):
                port = int(marker.read_text().splitlines()[0])
                for child in family.launcher.children(recursive=True):
                    if child.name().lower() == 'msedgewebview2.exe' and owns_port(child, port):
                        return port
    port = wait(own_webview, 45, 'isolated WebView2 not found')
    browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
    def own_page():
        for context in browser.contexts:
            if not context.pages:
                with suppress(Exception):
                    context.wait_for_event('page', timeout=500)
            for page in context.pages:
                # Run Playwright's event loop while WebView2 navigates from about:blank.
                page.wait_for_timeout(80)
                url = re.fullmatch(r'http://127\.0\.0\.1:(\d+)/', page.url)
                if url and owns_port(family.service, int(url[1])):
                    return page
    return wait(own_page, 20, 'no window attached to this launch')


def lucky_check(page, data, family):
    page.click('#searchTab')
    until(page, "!document.querySelector('.searchBody').inert && !$('lucky').disabled", 40)
    results = []
    for i in range(10):
        results.append(_lucky(page, '#luckyAgain' if i else '#lucky'))
        family.active()
        until(page, """(()=>{
            const icons=[...document.querySelectorAll('#shipArchive .glyphs img')]
            return icons.length>=12 && icons.every(img=>img.complete&&img.naturalWidth>0)
        })()""")
        assert page.locator('#archiveModel').evaluate("""canvas=>{
            const data=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
            for(let i=3;i<data.length;i+=64)if(data[i])return true
            return false
        }""")
    print('10 draws mean reveal / ready (s)',
          [round(mean(i[k] for i in results), 3) for k in (1, 2)], flush=True)
    page.click('#archiveClose')
    assert not list(data.rglob('*.sqlite'))


def scan(page, family, n):
    until(page, f"activeCount()==={n} && !starting && !!searchId", 45)
    ids = page.locator('#taskRail [data-pid]').evaluate_all('list=>list.map(e=>e.dataset.pid)')
    assert len(ids) == n, ids

    def counts():
        items = page.evaluate("ids=>api('watch',{ids}).then(data=>data.items)", ids)
        assert len(items) == n and all(i['job']['status'] == 'running' for i in items), items
        return [i['job']['done'] for i in items]

    wait(lambda: min(counts()) > 0, 90, 'tasks stalled')
    before = counts()
    roles, start_cpu, memory = family.stats()
    print(n, 'active projects, workers', roles, flush=True)
    assert roles.get('system', 0) >= 2 and roles.get('map', 0) >= 1, roles
    start = monotonic()
    for _ in range(10):
        page.wait_for_timeout(800)
        _, cpu, rss = family.stats()
        memory = max(memory, rss)
    after = counts()
    elapsed = monotonic() - start
    speed = (sum(after) - sum(before)) / elapsed
    assert all(b > a for a, b in zip(before, after)), (before, after)
    print('progress', before, after, round(speed, 2), 'addresses/s; service tree CPU %',
          round((cpu - start_cpu) * 100 / elapsed / os.cpu_count(), 2),
          'RSS MiB peak', round(memory, 1), flush=True)

def controls_check(page, family, data):
    def control(button):
        page.click(f'#jobControls [data-action={button}]')
    def run():
        page.click('#modes [value=continuous]')
        until(page, "currentJob.status==='running' && !starting && currentJob.done>0", 60)

    run()
    scan(page, family, 1)
    control('pause')
    until(page, "currentJob.status==='paused'")
    count = page.evaluate('currentJob.done')
    family.idle('pause')
    control('resume')
    until(page, f"currentJob.status==='running' && currentJob.done>{count}", 60)
    family.active()
    control('stop')
    until(page, "currentJob.status==='stopped'")
    family.idle('stop')
    run()
    family.active()
    page.click('#projectsTab')
    page.click('#saved .projectItem button.stop')
    page.click('#confirmBox [value=ok]')
    until(page, "!document.querySelector('#saved .projectItem')")
    family.idle('delete')
    assert not list(data.glob('projects/*/state.sqlite'))


def eight_check(page, family, data):
    page.click('#work')
    for i in range(4):
        previous = page.evaluate('blueprintId')
        page.click('#copy' if i else '#projectSave')
        wait(lambda: page.evaluate('blueprintId') not in (None, previous), 10, 'blueprint save')
    assert (data / 'blueprints/blueprints.sqlite').is_file()
    page.click('#searchTab')
    page.click('#addTasks')
    choices = page.locator('#pickList input[type=checkbox]')
    choices.nth(7).wait_for()
    assert choices.count() == 8
    for item in choices.all():
        item.check()
    page.select_option('#batchMode', 'continuous')
    page.click('#launchTasks')
    scan(page, family, 8)
    assert len(list(data.glob('projects/*/state.sqlite'))) == 8


def desktop_check():
    from tests.live import desktop_tools
    from scripts.package import NAME, VERSION
    package = Path(__file__).resolve().parents[1] / 'dist' / (NAME + ' ' + VERSION)
    psutil, sync_playwright = desktop_tools(package)
    service = package / 'runtime/python.exe'
    if not __debug__ or 'NMS_FINDER_TEST_DATA' not in (service.parent / 'src/main.py').read_text('utf-8'):
        raise RuntimeError('需要支持隔离数据目录的便携包，并启用断言')
    with TemporaryDirectory(prefix='Finder-EXE-') as root, TemporaryDirectory() as profile:
        data = Path(root)
        env = dict(os.environ, NMS_FINDER_TEST_DATA=root, WEBVIEW2_USER_DATA_FOLDER=profile,
                   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=(
                       '--remote-debugging-address=127.0.0.1 --remote-debugging-port=0'))
        with sync_playwright() as pw:
            launcher = psutil.Popen([str(package / (NAME + '.exe'))], cwd=package, env=env)
            family = None
            try:
                family = Family(launcher, service)
                page = attach(pw, Path(profile), family)
                errors = []
                page.on('pageerror', lambda exc: errors.append(str(exc)))
                page.wait_for_selector('#tree button')
                assert page.evaluate("init.source.status==='ready' && init.source.glyphsReady")
                # The service creates this marker only after validating our
                # empty, private test root. Never click a write control otherwise.
                assert (data / 'projects').is_dir() and not list((data / 'projects').iterdir())
                lucky_check(page, data, family)
                controls_check(page, family, data)
                eight_check(page, family, data)
                assert not errors, errors
                # Close while all eight searches are still running.
            finally:
                if family:
                    family.shutdown()
                elif launcher.is_running():
                    close_window(launcher.pid)
                    launcher.wait(20)


if __name__ == '__main__':
    from tests.live import optional_cli
    optional_cli(desktop_check)
