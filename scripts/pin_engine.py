"""Pin a trusted, locally built engine ZIP for a desktop release. Never downloads or runs it."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile
from threading import Event
from unittest.mock import patch
from zipfile import ZipFile

from src import release
from src.adapters import offline

ROOT = Path(__file__).resolve().parents[1]


def engine_url(origin):
    match = re.fullmatch(
        r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)'
        r'([A-Za-z0-9-]+)/NMS-Interceptor-Finder(?:\.git)?/?', origin, re.I)
    if not match:
        raise ValueError('Expected the GitHub origin of NMS-Interceptor-Finder.')
    owner = match[1]
    return (f'https://github.com/{owner}/NMS-Engine-CLI/releases/download/'
            f'v{offline.VERSION}/{offline.PACK_NAME}')


def pins(archive):
    if archive.name != offline.PACK_NAME or archive.stat().st_size > offline.MAX_PACK:
        raise ValueError('Expected the official win64 engine archive name and size range.')
    data = archive.read_bytes()
    with ZipFile(BytesIO(data)) as z:
        if z.getinfo('manifest.json').file_size > 65536:
            raise ValueError('Oversized manifest.')
        manifest = z.read('manifest.json')
    values = dict(PACK_SHA256=sha256(data).hexdigest(),
                  MANIFEST_SHA256=sha256(manifest).hexdigest())
    # Use the production file/ABI/protocol checks with the two proposed pins in
    # this maintainer process only. Establish the provenance before running this.
    with patch.multiple(offline, **values):
        offline.unpack(data, Event())
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    origin = subprocess.check_output(['git', 'remote', 'get-url', 'origin'],
                                     cwd=ROOT, text=True).strip()
    url = engine_url(origin)
    if url != engine_url(release.REPOSITORY):
        raise ValueError('origin and the desktop release repository do not agree.')
    values = dict(RELEASE_URL=url, **pins(args.archive))
    path = ROOT / 'src/adapters/offline.py'
    updated = original = path.read_bytes().decode('utf-8')
    for name, value in values.items():
        updated, count = re.subn(rf"^{name} = '[^'\r\n]+'", f"{name} = '{value}'",
                                 updated, flags=re.M)
        if count != 1:
            raise ValueError(f'Expected exactly one definition of {name}.')
    if original != updated:
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(updated.encode('utf-8'))
        try:
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    for name, value in values.items():
        print(name, value)
    print('PROTOCOL', offline.PROTOCOL)


if __name__ == '__main__':
    main()
