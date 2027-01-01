"""Host-only first run. Neither a path nor a URL is accepted from the web page."""
import json
import os
from pathlib import Path
import tempfile
from threading import Event, RLock, Thread
import webbrowser

if __package__.startswith('src.'):
    from ..release import VERSION, REPOSITORY
    from ..adapters.installation import find_game, verify_build
    from ..adapters.private import installed_source
    from ..adapters import offline, mirrors
    from ..adapters.bootstrap import ROOT, SetupError, install_reader, file_error, verified_executable
else:
    from release import VERSION, REPOSITORY
    from adapters.installation import find_game, verify_build
    from adapters.private import installed_source
    from adapters import offline, mirrors
    from adapters.bootstrap import ROOT, SetupError, install_reader, file_error, verified_executable

def settings_path():
    return Path(os.environ['LOCALAPPDATA']) / 'NMS-Interceptor-Finder-Public' / 'settings.json'


def restore_game():
    if 'NMS_GAME_DIR' in os.environ:
        return
    try:
        path = settings_path()
        if (not path.is_file() or path.stat().st_size > 65536
                or path.resolve(strict=True) != path.absolute()):
            return
        settings = json.loads(path.read_bytes())
        folder = settings.get('gameDirectory') if isinstance(settings, dict) else None
        game = find_game(folder) if isinstance(folder, str) else None
        if game:
            os.environ['NMS_GAME_DIR'] = str(game)
    except (OSError, ValueError, RuntimeError, RecursionError):
        # A moved installation or broken preferences must not block startup.
        return


def remember_game(game):
    path = settings_path()
    if path.parent.resolve() != path.parent.absolute() or path.is_symlink():
        raise OSError('settings')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        json.dump({'gameDirectory': str(game)}, file, ensure_ascii=False)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    # Only this service and its own readers inherit the choice.
    os.environ['NMS_GAME_DIR'] = str(game)


def open_repository():
    try:
        if hasattr(os, 'startfile'):
            os.startfile(REPOSITORY)
            return True
        return bool(webbrowser.open_new_tab(REPOSITORY))
    except (OSError, webbrowser.Error):
        return False


def choose_components():
    """Single ZIP only. No shell execution or change of working directory."""
    import ctypes as ct
    from ctypes import wintypes as wt
    if os.name != 'nt':
        raise SetupError('请在 Windows 桌面版选择组件。')

    class OpenFileName(ct.Structure):
        _fields_ = [
            ('lStructSize', wt.DWORD), ('hwndOwner', wt.HWND), ('hInstance', wt.HINSTANCE),
            ('lpstrFilter', wt.LPCWSTR), ('lpstrCustomFilter', wt.LPWSTR),
            ('nMaxCustFilter', wt.DWORD), ('nFilterIndex', wt.DWORD),
            ('lpstrFile', wt.LPWSTR), ('nMaxFile', wt.DWORD), ('lpstrFileTitle', wt.LPWSTR),
            ('nMaxFileTitle', wt.DWORD), ('lpstrInitialDir', wt.LPCWSTR), ('lpstrTitle', wt.LPCWSTR),
            ('Flags', wt.DWORD), ('nFileOffset', wt.WORD), ('nFileExtension', wt.WORD),
            ('lpstrDefExt', wt.LPCWSTR), ('lCustData', wt.LPARAM), ('lpfnHook', wt.LPVOID),
            ('lpTemplateName', wt.LPCWSTR), ('pvReserved', wt.LPVOID),
            ('dwReserved', wt.DWORD), ('FlagsEx', wt.DWORD),
        ]

    dialog = ct.WinDLL('comdlg32')
    dialog.GetOpenFileNameW.argtypes = [ct.POINTER(OpenFileName)]
    dialog.GetOpenFileNameW.restype = wt.BOOL
    buf = ct.create_unicode_buffer(32768)
    form = OpenFileName(lStructSize=ct.sizeof(OpenFileName), nMaxFile=len(buf),
                        lpstrFile=ct.cast(buf, wt.LPWSTR), lpstrTitle='导入离线组件包',
                        lpstrFilter='独立引擎包 (*.zip)\0*.zip\0\0',
                        nFilterIndex=1, Flags=0x80000 | 0x1000 | 0x800 | 0x8 | 0x4 | 0x2000000)
    if not dialog.GetOpenFileNameW(ct.byref(form)):
        if dialog.CommDlgExtendedError():
            raise SetupError('文件选择窗口未能打开，请重试或把组件包放到程序旁边再启动。')
        return ()
    return (Path(buf.value),)


def components():
    return [dict(name=label, filename=offline.PACK_NAME, url=url) for label,url in mirrors.endpoints()]


class Configuration:
    actions = ('setupStatus', 'setupInstall', 'setupImport', 'setupChoose', 'openGithub')

    def __init__(self, root, source, activate, *, desktop=None):
        self.root = root
        self.activate = activate
        self.lock = RLock()
        self.cancel = Event()
        self.thread = None
        self.ready = source.status == 'ready'
        self.resources = self.ready or source.status == 'resources'
        self.engine = self.ready or verified_executable(root) is not None
        self.game = self.resources or bool(find_game())
        self.revision = 0
        self.busy = self.failed = False
        self.percent = 100 if self.ready else 0
        self.message = ''
        self.diagnostics = ()
        self.desktop = desktop if desktop is not None else (ROOT.parent if (ROOT / 'python314._pth').is_file() else None)
        if not self.ready:
            if not self.game:
                self.message = '没找到游戏，请手动选择游戏文件夹。'
            elif self.resources or source.status in ('incompatible','unverified'):
                self.message = source.reason
            else:
                self.message = '已找到游戏。可从 GitHub 下载独立引擎，也可从 Q 群 1136223291 获取离线包。'

        if not self.engine and self.desktop is not None:
            try:
                paths = offline.discover(self.desktop)
            except (OSError, SetupError) as exc:
                self.failed = True
                self.message = str(file_error(exc) if isinstance(exc, OSError) else exc)
            else:
                if paths:
                    self._start('auto', paths)

    def status(self):
        with self.lock:
            return dict(available=True, engine=self.engine, game=self.game, ready=self.ready,
                        resources=self.resources, busy=self.busy, progress=self.percent, message=self.message,
                        failed=self.failed, revision=self.revision, version=VERSION, repository=REPOSITORY,
                        diagnostics=list(self.diagnostics), components=[] if self.engine else components(),
                        missing=[])

    def __call__(self, request):
        action = request.get('action')
        if set(request) != {'action'} or action not in self.actions:
            raise ValueError('配置请求无效')
        if action == 'openGithub':
            return {'opened': open_repository()}
        with self.lock:
            if action != 'setupStatus' and not (self.ready or self.busy or self.cancel.is_set()):
                if action != 'setupImport' or not self.engine:
                    self._start(action)
            return self.status()

    def _start(self, action, paths=()):
        self.busy, self.failed, self.percent = True, False, 0
        self.diagnostics = ()
        self.message = {
            'setupChoose':'请在弹出的窗口中选择游戏文件夹。',
            'setupImport':'请选择 NMS-Engine-CLI-win64.zip。',
            'auto':'已找到独立引擎包，正在自动配置，无需联网。',
        }.get(action, '正在准备运行环境…')
        self.thread = Thread(target=self._run, args=(action, paths), name='first-use', daemon=True)
        self.thread.start()

    def _progress(self, percent, message):
        with self.lock:
            if self.cancel.is_set():
                raise InterruptedError
            self.percent = max(self.percent, min(94, int(percent)))
            self.message = message if percent < 100 else '正在检查游戏版本…'

    def _run(self, action, paths):
        try:
            message = self._configure(action, paths)
            failed = False
        except InterruptedError:
            message, failed = '已取消配置。', False
        except SetupError as exc:
            message, failed = str(exc), True
            with self.lock:
                self.diagnostics = exc.diagnostics
        except FileExistsError:
            message, failed = '独立引擎目录已存在，未覆盖已有文件。请重启软件，若仍提示校验失败，请移开旧版目录后再导入。', True
        except OSError as exc:
            problem = file_error(exc)
            message, failed = str(problem), True
            with self.lock:
                self.diagnostics = problem.diagnostics
        except Exception:
            message, failed = '配置未完成，请检查网络和磁盘可用空间后重试。', True
        with self.lock:
            self.busy = False
            self.message = message
            self.failed = failed
            if not failed and (self.engine or self.resources):
                self.percent = 100

    def _configure(self, action, paths):
        if action == 'setupChoose':
            selected = find_game(choose=True)
            if selected is None:
                return '未更改位置。请选择同时包含 Binaries 和 GAMEDATA 的游戏文件夹。'
            self._progress(20, '正在核对游戏版本…')
            try:
                verify_build(selected)
            except (OSError, ValueError):
                return '游戏版本或资源包不匹配，未更改位置。可到 GitHub 查看兼容版本。'
            with self.lock:
                if self.cancel.is_set():
                    raise InterruptedError
                remember_game(selected)
                self.game = True
        elif not self.engine:
            options = {}
            if action in ('auto', 'setupImport'):
                paths = paths if action == 'auto' else choose_components()
                if not paths:
                    return '未选择文件，可以重新导入或联网配置。'
                self._progress(1, '正在校验本地引擎，无需联网…')
                data = offline.collect(paths, self.cancel, automatic=action == 'auto')
                options = dict(supplied=data, offline=True)
            log = install_reader(self.root, self._progress, self.cancel, **options)
            with self.lock:
                self.engine = True
                self.diagnostics = tuple(log) if isinstance(log, (list,tuple)) else ()
        with self.lock:
            if self.cancel.is_set():
                raise InterruptedError
            self.game = bool(find_game())
            if not self.game:
                return '引擎已装好。请选择包含 Binaries 和 GAMEDATA 的游戏文件夹。'
            self.percent = 96
            self.message = '正在核对游戏并加载飞船部件…'
        source = installed_source(self.root)
        if source.status == 'incompatible':
            return '暂不支持当前游戏版本，请选择其他安装位置或到 GitHub 查看更新。'
        if source.status not in ('ready','resources'):
            raise SetupError(source.reason or '未能读取飞船模型，请检查游戏文件或重新解压主程序。')
        try:
            with self.lock:
                if self.cancel.is_set():
                    raise InterruptedError
                self.activate(source)
                self.resources = True
                self.ready = self.engine = source.status == 'ready'
                self.revision += 1
        except BaseException:
            for worker in (source.provider, source.model):
                if worker:
                    worker.close()
            raise
        return ('独立引擎已就绪，正在刷新…' if self.ready else
                '已找到游戏，正在打开 3D 工坊。寻船和定位可单独配置引擎。')

    def close(self):
        with self.lock:
            self.cancel.set()
            thread = self.thread
        if thread:
            thread.join(timeout=2)
