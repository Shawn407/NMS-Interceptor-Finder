"""Find a local installation. This module only reads registry keys and launcher metadata."""
import os
from pathlib import Path
import re


def _local(value):
    """Reject relative, UNC and device paths before probing the filesystem."""
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        return None
    if os.name == 'nt' and not re.fullmatch('[A-Za-z]:', path.drive):
        return None
    return path


def _game(value):
    root = _local(value)
    if root is None:
        return None
    try:
        root = _local(root.resolve(strict=True))
        if root is None:
            return None
        exe = (root / 'Binaries' / 'NMS.exe').resolve(strict=True)
        packs = (root / 'GAMEDATA' / 'PCBANKS').resolve(strict=True)
        if (exe.is_relative_to(root) and packs.is_relative_to(root)
                and exe.is_file() and packs.is_dir()):
            return root
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _registry():
    if os.name != 'nt':
        return
    import winreg

    def read(key, name):
        try:
            value, kind = winreg.QueryValueEx(key, name)
        except OSError:
            return ''
        if kind == winreg.REG_EXPAND_SZ:
            return winreg.ExpandEnvironmentStrings(value)
        return value if kind == winreg.REG_SZ else ''

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            access = winreg.KEY_READ | view
            for subkey, name, kind in (
                (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 275850',
                 'InstallLocation', 'game'),
                (r'SOFTWARE\Valve\Steam', 'SteamPath', 'steam'),
                (r'SOFTWARE\Valve\Steam', 'InstallPath', 'steam'),
            ):
                try:
                    with winreg.OpenKey(hive, subkey, 0, access) as key:
                        value = read(key, name)
                except OSError:
                    continue
                if value:
                    yield kind, value
            try:
                with winreg.OpenKey(hive, r'SOFTWARE\GOG.com\Games', 0, access) as games:
                    for index in range(winreg.QueryInfoKey(games)[0]):
                        try:
                            entry = winreg.EnumKey(games, index)
                            with winreg.OpenKey(games, entry, 0, access) as key:
                                title = read(key, 'gameName') or read(key, 'name')
                                if re.sub('[^a-z]', '', title.casefold()) == 'nomanssky':
                                    yield 'game', read(key, 'path')
                        except OSError:
                            continue
            except OSError:
                continue


def _values(apps, filename):
    """Read bounded, quoted Steam key/value records in old and modern layouts."""
    limit = 2 * 1024 * 1024
    try:
        base = apps.resolve(strict=True)
        path = (base / filename).resolve(strict=True)
        if not path.is_relative_to(base) or not path.is_file():
            return
        with path.open('rb') as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            return
        for line in data.decode('utf-8-sig').splitlines():
            pair = re.fullmatch(r'\s*"(\w+)"\s+"([^"]*)"\s*', line)
            if pair:
                yield pair[1].casefold(), pair[2].replace('\\\\', '\\')
    except (OSError, ValueError, RuntimeError):
        return


def _steam(steam):
    apps = steam / 'steamapps'
    libraries = [apps]
    for key, value in _values(apps, 'libraryfolders.vdf'):
        if key == 'path' or key.isdecimal():
            library = _local(value)
            if library is not None:
                libraries.append(library / 'steamapps')
    for folder in dict.fromkeys(libraries):
        for key, value in _values(folder, 'appmanifest_275850.acf'):
            if (key == 'installdir' and value and not value.endswith(('.', ' '))
                    and not re.search(r'[\\/:*?"<>|\x00-\x1f]', value)):
                yield folder / 'common' / value
        yield folder / 'common' / "No Man's Sky"


def _choose():
    """Windows folder picker, including embedded CPython installations without Tk."""
    if os.name != 'nt':
        return None
    import ctypes as ct
    from ctypes import wintypes as wt

    class BrowseInfo(ct.Structure):
        _fields_ = [('owner', wt.HWND), ('root', ct.c_void_p),
                    ('display', wt.LPWSTR), ('title', wt.LPCWSTR),
                    ('flags', wt.UINT), ('callback', ct.c_void_p),
                    ('data', wt.LPARAM), ('image', ct.c_int)]

    shell = ct.WinDLL('shell32')
    ole = ct.WinDLL('ole32')
    browse = shell.SHBrowseForFolderW
    browse.argtypes = [ct.POINTER(BrowseInfo)]
    browse.restype = ct.c_void_p
    get_path = shell.SHGetPathFromIDListEx
    get_path.argtypes = [ct.c_void_p, wt.LPWSTR, wt.DWORD, wt.DWORD]
    get_path.restype = wt.BOOL
    ole.CoTaskMemFree.argtypes = [ct.c_void_p]
    ole.CoTaskMemFree.restype = None
    if ole.CoInitializeEx(None, 2) < 0:
        return None
    try:
        # File system folders, modern dialog, editable path, no new-folder button.
        display = ct.create_unicode_buffer(260)
        info = BrowseInfo(display=ct.cast(display, wt.LPWSTR),
                          title='选择无人深空安装目录（包含 Binaries 和 GAMEDATA）',
                          flags=0x0001 | 0x0050 | 0x0200)
        item = browse(ct.byref(info))
        if item:
            try:
                buffer = ct.create_unicode_buffer(32768)
                if get_path(item, buffer, len(buffer), 0):
                    return buffer.value
            finally:
                ole.CoTaskMemFree(item)
    finally:
        ole.CoUninitialize()
    return None


def find_game(explicit=None, *, choose=False) -> Path | None:
    """An explicit choice, including cancellation, never falls back to a different copy."""
    if choose:
        return _game(_choose())
    if explicit is not None or 'NMS_GAME_DIR' in os.environ:
        return _game(explicit if explicit is not None else os.environ['NMS_GAME_DIR'])

    candidates = list(_registry())
    for name in ('ProgramFiles(x86)', 'ProgramFiles'):
        base = _local(os.environ.get(name))
        if base is not None:
            candidates.extend([('steam', base / 'Steam'),
                               ('game', base / 'GOG Galaxy' / 'Games' / "No Man's Sky")])
    for kind, value in dict.fromkeys(candidates):
        root = _local(value)
        if root is not None:
            for path in _steam(root) if kind == 'steam' else [root]:
                result = _game(path)
                if result is not None:
                    return result
    return None


# Compatibility identifiers, shared by the GUI and the isolated reader.
BUILD = "89581640-1796725434-97"
IMAGE = "6b656b4f213c0f310e5a5b89f684829913f21812b67cae8aa846c480d0f12521"
BANKS = "5d35cda534ed648037ddd2374f9fd5961ac612d9a9007d964f759328d2ee5a64"


def verify_build(game):
    """Pin the image and archive set independently of installation timestamps."""
    import hashlib
    import json
    exe = (game / 'Binaries/NMS.exe').resolve(strict=True)
    folder = (game / 'GAMEDATA/PCBANKS').resolve(strict=True)
    if not exe.is_relative_to(game) or not folder.is_relative_to(game):
        raise ValueError('游戏文件指向安装目录之外')
    packs = sorted(folder.glob('*.pak'))
    if exe.stat().st_size != 89581640 or len(packs) != 97:
        raise ValueError('游戏版本或资源包数量不匹配')
    with exe.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != IMAGE:
            raise ValueError('当前游戏程序版本尚未适配')
    headers = []
    for path in packs:
        if path.resolve(strict=True).parent != folder or not path.is_file():
            raise ValueError('资源文件路径不安全')
        with path.open('rb') as stream:
            headers.append([path.name.lower(), path.stat().st_size,
                            hashlib.sha256(stream.read(4096)).hexdigest()])
    if hashlib.sha256(json.dumps(headers).encode()).hexdigest() != BANKS:
        raise ValueError('当前资源包版本尚未适配')
    return packs
