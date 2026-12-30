"""Prerequisites for explicit local integration checks, never resolved on import."""
import os
from pathlib import Path
from unittest import SkipTest

from src.adapters.private import installed_source


def engine_root():
    profile = os.environ.get("LOCALAPPDATA")
    if not profile or not Path(profile).is_absolute():
        raise SkipTest("需要 Windows 本机应用数据目录")
    return Path(profile) / "NMS-Interceptor-Finder-Engine"


def _close(source):
    for worker in (source.provider, source.model):
        if worker:
            worker.close()


def require_live(root=None):
    """Return a verified source. The caller closes both workers when finished."""
    source = installed_source(engine_root() if root is None else Path(root))
    if source.status == "ready":
        return source
    _close(source)
    if source.status in {"offline", "resources", "incompatible"}:
        raise SkipTest(source.reason or "未安装兼容的本机引擎与游戏资源")
    raise RuntimeError(source.reason or "本机引擎核验失败")


def checked_engine():
    """Verify the environment before tests that launch a dedicated worker."""
    root = engine_root()
    _close(require_live(root))
    return root


def browser_api():
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        if exc.name != "playwright":
            raise
        raise SkipTest("浏览器检查需要安装 Playwright") from exc
    return sync_playwright


def desktop_tools(package):
    if not (package / "runtime/python.exe").is_file():
        raise SkipTest("请先构建当前版本的 Windows 便携包")
    try:
        import psutil
    except ModuleNotFoundError as exc:
        if exc.name != "psutil":
            raise
        raise SkipTest("桌面检查需要安装 psutil") from exc
    sync_playwright = browser_api()
    checked_engine()
    return psutil, sync_playwright


def optional_cli(callback, *args):
    """Only a missing prerequisite may skip a manual check."""
    if not __debug__:
        raise RuntimeError("本项检查需要启用断言")
    try:
        return callback(*args)
    except SkipTest as exc:
        print("已跳过 ·", exc, flush=True)
