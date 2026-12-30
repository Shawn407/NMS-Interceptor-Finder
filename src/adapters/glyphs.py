"""Read only the numbered portal icons with the isolated, local Python environment."""
import base64
import json
from pathlib import Path
from io import BytesIO

DIGITS='0123456789ABCDEF'


def extract():
    from hgpaktool import HGPAKFile
    from PIL.DdsImagePlugin import DdsImageFile
    import os
    root=Path(os.environ['NMS_GAME_DIR']).resolve(strict=True)
    archive=(root/'GAMEDATA/PCBANKS/NMSARC.TexUI.pak').resolve(strict=True)
    if not archive.is_relative_to(root):
        raise ValueError('安装位置不符')
    files=[f'textures/ui/frontend/icons/update3/portalsymbol.{c.lower()}.dds' for c in DIGITS]
    with HGPAKFile(archive) as pak:
        entries=dict(pak.extract(filters=files))
    encoded={}
    for c,path in zip(DIGITS,files):
        data=entries[path]
        if len(data)>262144:
            raise ValueError('图标大小异常')
        with DdsImageFile(BytesIO(data)) as image:
            if image.size!=(256,256) or image.mode!='RGBA':
                raise ValueError('图标尺寸不符')
            if image.getchannel('A').getextrema()!=(0,255):
                raise ValueError('图标透明度异常')
            out=BytesIO()
            image.save(out,format='PNG')
            encoded[c]=base64.b64encode(out.getvalue()).decode('ascii')
    return encoded


def load(root,executable):
    import os
    import subprocess
    from .installation import find_game
    try:
        game=find_game()
        if game is None:
            return {}
        # The desktop service is already reading the launcher's control pipe.
        # Inheriting that busy handle can stall a Windows child until shutdown.
        proc=subprocess.run([executable,'-I','-B','-X','utf8',str(Path(__file__).resolve())],
                            cwd=root,env=dict(os.environ,NMS_GAME_DIR=str(game)),
                            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=8,check=True)
        data=json.loads(proc.stdout)
        result={c:base64.b64decode(data[c],validate=True) for c in DIGITS}
        if len(set(result.values()))==16:
            return result
    except (OSError,subprocess.SubprocessError,KeyError,ValueError,TypeError):
        pass
    return {}


if __name__=='__main__':
    print(json.dumps(extract()))
