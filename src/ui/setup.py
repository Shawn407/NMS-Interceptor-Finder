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
    from ..adapters.bootstrap import SetupError, install_reader
else:
    from release import VERSION, REPOSITORY
    from adapters.installation import find_game, verify_build
    from adapters.private import installed_source
    from adapters.bootstrap import SetupError, install_reader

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


class Configuration:
    actions = ('setupStatus', 'setupInstall', 'setupChoose', 'openGithub')

    def __init__(self, root, source, activate):
        self.root = root
        self.activate = activate
        self.lock = RLock()
        self.cancel = Event()
        self.thread = None
        self.ready = source.status == 'ready'
        self.engine = self.ready or (root / 'worker.py').is_file()
        self.game = self.ready or bool(find_game())
        self.revision = 0
        self.busy = self.failed = False
        self.percent = 100 if self.ready else 0
        self.message = ''
        if not self.ready:
            if self.engine and self.game:
                self.message = source.reason
                self.failed = source.status != 'incompatible'
            elif not self.game:
                self.message = '没找到游戏，请手动选择游戏文件夹。' + ('' if self.engine else '首次配置需联网下载约 38 MB。')
            else:
                self.message = '已找到游戏。首次使用需联网下载约 38 MB 的运行组件，只需一次。'

    def status(self):
        with self.lock:
            return dict(available=True, engine=self.engine, game=self.game, ready=self.ready,
                        busy=self.busy, progress=self.percent, message=self.message,
                        failed=self.failed, revision=self.revision, version=VERSION, repository=REPOSITORY)

    def __call__(self, request):
        action = request.get('action')
        if set(request) != {'action'} or action not in self.actions:
            raise ValueError('配置请求无效')
        if action == 'openGithub':
            return {'opened': open_repository()}
        with self.lock:
            if action != 'setupStatus' and not (self.ready or self.busy or self.cancel.is_set()):
                self.busy, self.failed, self.percent = True, False, 0
                self.message = '请在弹出的窗口中选择游戏文件夹。' if action == 'setupChoose' else '正在准备运行环境…'
                self.thread = Thread(target=self._run, args=(action,), name='first-use', daemon=True)
                self.thread.start()
            return self.status()

    def _progress(self, percent, message):
        with self.lock:
            if self.cancel.is_set():
                raise InterruptedError
            self.percent = max(self.percent, min(94, int(percent)))
            self.message = message if percent < 100 else '正在检查游戏版本…'

    def _run(self, action):
        try:
            message = self._configure(action)
            failed = False
        except InterruptedError:
            message, failed = '已取消配置。', False
        except SetupError as exc:
            message, failed = str(exc), True
        except FileExistsError:
            message, failed = '配置目录已存在。请先关闭其他窗口，再重试。已有文件会保留。', True
        except Exception:
            message, failed = '配置未完成，请检查网络和磁盘可用空间后重试。', True
        with self.lock:
            self.busy = False
            self.message = message
            self.failed = failed
            if not failed and self.engine:
                self.percent = 100

    def _configure(self, action):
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
                if not self.engine:
                    return '已记住游戏位置。点击一键配置，首次需联网下载约 38 MB。'
        elif not self.engine:
            install_reader(self.root, self._progress, self.cancel)
            with self.lock:
                self.engine = True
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
        if source.status != 'ready':
            raise SetupError('引擎尚未启用。请检查游戏文件是否完整，再点重试。')
        try:
            with self.lock:
                if self.cancel.is_set():
                    raise InterruptedError
                self.activate(source)
                self.ready = True
                self.revision += 1
        except BaseException:
            for worker in (source.provider, source.model):
                if worker:
                    worker.close()
            raise
        return '配置完成，正在打开原生工坊。'

    def close(self):
        with self.lock:
            self.cancel.set()
            thread = self.thread
        if thread:
            thread.join(timeout=2)
