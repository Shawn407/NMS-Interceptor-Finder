from contextlib import contextmanager, ExitStack
from threading import Thread, Event
import webbrowser
import os
import sys
import json
from pathlib import Path

if __package__:
    from .search.projects import Projects, locate
    from .supercharge.scan import Locator
    from .search.jobs import Jobs
    from .search.lucky import Lucky
    from .storage.blueprints import Blueprints
    from .storage.library import Library
    from .storage.projects import Store
    from .adapters.source import Source
    from .designer.workshop import Workshop
    from .ui.server import create_server
else:
    from search.projects import Projects, locate
    from supercharge.scan import Locator
    from search.jobs import Jobs
    from search.lucky import Lucky
    from storage.blueprints import Blueprints
    from storage.library import Library
    from storage.projects import Store
    from adapters.source import Source
    from designer.workshop import Workshop
    from ui.server import create_server


def _lucky_source(source):
    """Share the checked catalogue, isolate the cancellation of each client."""
    if not source.identity or not source.info()['modelReady']:
        return None
    if __package__:
        from .adapters.private import Private,BUILD,PACKAGE_ID,helper_digest
    else:
        from adapters.private import Private,BUILD,PACKAGE_ID,helper_digest
    provider=source.provider
    if type(provider) is not Private or not provider.encounter_check or source.build!=BUILD:
        return None
    try:
        if helper_digest(provider.root)!=PACKAGE_ID:
            return None
    except (OSError,ValueError):
        return None
    if __package__:
        from .adapters.pool import Pool
    else:
        from adapters.pool import Pool
    pool=Pool(provider.root)
    return pool.source('lucky',source.model)


@contextmanager
def _services(data_root, source):
    root=Path(__file__).resolve().parents[1]/'examples'
    presets=[json.loads((root/(name+'.json')).read_bytes()) for name in
             ('workshop-heavy','long-flip','compact-basic','compact-tank')]
    source=source or Source()
    if source.info()['catalogueReady']:
        workshop=Workshop(presets,rows=source.model.rows,build=source.model.build)
    else:
        workshop=Workshop(presets)
    if data_root is None:
        data_root=Path(os.environ['LOCALAPPDATA'])/'NMS-Interceptor-Finder-Public'
    store=Store(data_root)
    draw_source=_lucky_source(source)
    pool=getattr(getattr(draw_source,'provider',None),'pool',None)
    jobs=Jobs(store,pool.source('jobs',source.model) if pool else source)
    lucky=Lucky(draw_source)
    locator=None
    if pool:
        source=pool.source('lookup',source.model)
        # A cancelled scan must not discard a preview for the next portal.
        def lookup(code,galaxy):
            return locate(pool.locator_source(source.model,galaxy),code,specified=True)
        locator=Locator(pool.client('sites'),lookup)
    dispatch=Projects(workshop,source,store,jobs,Library(data_root),Blueprints(data_root),lucky,locator)

    try:
        if pool:
            pool.preheat()
            lucky.prime()
        yield dispatch
    finally:
        if locator:
            locator.stop()
        lucky.close()
        jobs.close()
        if pool:
            pool.close()
            locator.close()


@contextmanager
def serve(opener=None, data_root=None, source=None, *, engine_root=None):
    # Tests and callers supplying a source do not gain machine-level controls.
    source = source or Source()
    with ExitStack() as lifetime:
        initial = lifetime.enter_context(_services(data_root, source))
        server = lifetime.enter_context(create_server(initial))
        if engine_root is not None:
            if __package__:
                from .ui.setup import Configuration
            else:
                from ui.setup import Configuration

            def activate(reader):
                # Only replace an offline session. Build the full graph before
                # exposing it. The offline dispatcher can finish pending calls.
                with ExitStack() as pending:
                    dispatch = pending.enter_context(_services(data_root, reader))
                    for worker in (reader.provider, reader.model):
                        if worker:
                            lifetime.callback(worker.close)
                    lifetime.enter_context(pending.pop_all())
                    server.dispatch = dispatch

            server.configuration = Configuration(engine_root, source, activate)
        server.worker = Thread(target=server.serve_forever, args=(.05,), daemon=True)
        server.worker.start()
        try:
            (opener or webbrowser.open)(f'http://127.0.0.1:{server.server_port}/')
            yield server
        finally:
            server.shutdown()
            server.worker.join()
            if engine_root is not None:
                server.configuration.close()


if __name__ == '__main__':
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if __package__:
        from .adapters.private import installed_source
    else:
        from adapters.private import installed_source
    data_root=None
    if 'NMS_FINDER_TEST_DATA' in os.environ:
        # A real WebView2 launch can be tested without opening a player's data.
        import tempfile
        path=Path(os.environ['NMS_FINDER_TEST_DATA'])
        if (not path.is_absolute() or not path.name.startswith('Finder-EXE-')
                or path.resolve(strict=True)!=path or path.parent!=Path(tempfile.gettempdir()).resolve()
                or not path.is_dir() or any(path.iterdir())):
            raise SystemExit('测试根目录无效')
        (path/'projects').mkdir()
        data_root=path
    if __package__:
        from .adapters.installation import find_game
    else:
        from adapters.installation import find_game
    from src.ui.setup import restore_game, remember_game
    import argparse
    args=argparse.ArgumentParser(description='无人深空拦截机寻找器')
    args.add_argument('--desktop',action='store_true',help=argparse.SUPPRESS)
    args.add_argument('--remember-game',action='store_true',help=argparse.SUPPRESS)
    group=args.add_mutually_exclusive_group()
    group.add_argument('--choose-game',action='store_true',help='手动选择游戏安装目录')
    group.add_argument('--game-dir',help='游戏安装根目录')
    cli=args.parse_args()
    if cli.choose_game or cli.game_dir is not None:
        selected=find_game(cli.game_dir,choose=cli.choose_game)
        if not selected:
            args.error('未选中有效游戏安装目录')
        os.environ['NMS_GAME_DIR']=str(selected)
    if cli.remember_game or cli.choose_game:
        selected = find_game()
        if selected:
            try:
                remember_game(selected)
            except OSError:
                pass  # The one-session selection still works.
    restore_game()
    engine_root = Path(os.environ['LOCALAPPDATA'])/'NMS-Interceptor-Finder-Engine'
    local=installed_source(engine_root)
    try:
        if '--desktop' in sys.argv:
            with serve(lambda url:print(url,flush=True),data_root=data_root,source=local, engine_root=engine_root):
                sys.stdin.readline()
        else:
            with serve(data_root=data_root,source=local, engine_root=engine_root) as app:
                print(f'http://127.0.0.1:{app.server_port}/  Ctrl+C 退出', flush=True)
                Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        for worker in (local.provider,local.model):
            if worker:
                worker.close()
