"""Read-only, local WebGL transport for the selected Sentinel components."""
from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
import struct
from types import FunctionType

import numpy as np

import appearance
import coating
import emit
from shapes import anim, gamefiles, gamemeta, generator, model3d, textures


def _encode(array, dtype):
    return b64encode(np.ascontiguousarray(array,dtype=dtype).tobytes()).decode('ascii')


def _sample(image,uv):
    """Bilinear top-down DDS sampling with wrap in both directions."""
    src = np.asarray(image)
    h,w = src.shape[:2]
    uv = np.asarray(uv,dtype=np.float32)
    if not np.isfinite(uv).all():
        raise ValueError('贴图坐标无效')
    sx,sy = (np.remainder(uv,1) * np.array([w,h],dtype=np.float32) - .5).T
    x0 = np.floor(sx).astype(np.int32)
    y0 = np.floor(sy).astype(np.int32)
    ux = (sx-x0).astype(np.float32)[:,None]
    uy = (sy-y0).astype(np.float32)[:,None]
    x1,y1 = (x0+1)%w,(y0+1)%h
    x0,y0 = x0%w,y0%h
    top = src[y0,x0,:3]*(1-ux)+src[y0,x1,:3]*ux
    bottom = src[y1,x0,:3]*(1-ux)+src[y1,x1,:3]*ux
    return top*(1-uy)+bottom*uy


def _preselected(pairs,ship):
    """The caller already chose a concrete option for each supplied slot."""
    return pairs


def _bind_walk():
    # Reuse the reviewed natural selection branch verbatim, including its
    # references, fixed cockpit parts and pose collection. Give it a private
    # namespace so no search thread sees the designer's selection.
    source = model3d.ship_meshes
    return FunctionType(source.__code__,dict(source.__globals__,generate=_preselected),
                        '_walk_selected',source.__defaults__,source.__closure__)


_walk_selected = _bind_walk()


def _meshes(pairs,flying):
    scene = {}
    _walk_selected(pairs,appearance.SHIP,collect=scene)
    pose = anim.ship_pose(appearance.SHIP,flying,scene)
    joints = anim.driven(appearance.SHIP,scene)
    if flying and not pose:
        raise ValueError('缺少飞行姿态')
    raw = _walk_selected(pairs,appearance.SHIP,pose=pose,joints=joints)
    return list(appearance._instances(raw,pose))


@lru_cache(128)
def _uniforms(material):
    """Read colours for materials without a diffuse map, including eye lights."""
    _,_,mat,_ = textures._scene_layouts()
    field = gamemeta.exe_meta().element(mat,'Uniforms_Float')
    b = gamefiles.read(material)
    if not mat.matches(b):
        raise ValueError('材质版本不符')
    base,n = gamefiles.array(b,0x20+mat.off('Uniforms_Float'))
    return {gamefiles.vstr(b,base+i*field.size+field.off('Name')):
            struct.unpack_from('<4f',b,base+i*field.size+field.off('Values'))
            for i in range(n)}


def _channels(colours):
    overlay = coating._id(colours.get('SENTINELPROC.OVERLAY','1'))
    active = ['SENTINELPROC.FIXED','SENTINELPROC.OVERLAY']
    if overlay!='1':
        active.extend(('SENTINELPROC.BASE','Paint.Primary'))
    if overlay=='4':
        active.append('Paint.Alternative1')
    return active


def _paint(mesh,colours,images,glow):
    mat = mesh['material']
    sampler = coating._sampler(gamefiles.norm(mat))
    uniform = _uniforms(mat)
    rgba = np.asarray(uniform['gMaterialColourVec4'],np.float32)
    if sampler:
        if sampler not in images:
            surface = coating.surface(mat,colours)
            if surface is None:
                raise ValueError('机身贴图或涂装选项不可用')
            images[sampler] = np.asarray(surface)
        rgb = _sample(images[sampler],mesh['uv'])*rgba[:3]
    else:
        rgb = np.broadcast_to(rgba[:3]*255,mesh['positions'].shape)
    channels = _channels(colours) if sampler and sampler[1] else []
    return _shade(mesh,rgb,uniform,glow),channels


def _shade(mesh,rgb,uniform,glow):
    """Studio lighting shared by the local Sentinel and Living Ship samplers."""
    if glow:
        gain = uniform.get('gMaterialParams2Vec4',(0,))[0]
        rgb = rgb*min(2.4,1.2+.12*max(0,gain))
    else:
        # Broad studio fill and directional light in the ship's Y-up coordinates.
        # Preserve the DDS pattern and add a weak grazing reflection to dark metal.
        normal = mesh['normals']
        key = np.maximum(0,normal @ np.array([-.42,.80,.43],np.float32))
        rim = np.maximum(0,normal @ np.array([.66,.45,-.60],np.float32))
        rgb = rgb*(.92+.35*key+.20*rim)[:,None]+(4+11*key+7*rim**4)[:,None]
    if not np.isfinite(rgb).all():
        raise ValueError('颜色无效')
    return np.rint(rgb).clip(0,255).astype(np.uint8)


def _selection(selections):
    groups = generator.all_parts(appearance.SHIP)
    paths = {}
    pairs = []
    seen = set()
    for row in selections:
        path = row['path']
        oid = row['optionId']
        group = path.rsplit('/',1)[-1]
        if path in seen or oid not in groups.get(group,()):
            raise ValueError('无效或重复的部件槽')
        seen.add(path)
        canonical = generator.stored_id(oid)
        pairs.append((group,canonical))
        paths.setdefault(canonical,[]).append(path)
    return pairs,paths


def _owner(mesh,paths):
    if not mesh['owner']:
        return ''
    candidates = paths[mesh['owner']]
    if len(candidates)==1:
        return candidates[0]
    names = {x.upper() for x in mesh['path']}
    scores = [(sum(x.upper() in names for x in path.split('/')[1::2]),path)
              for path in candidates]
    best = max(score for score,_ in scores)
    result = [path for score,path in scores if score==best]
    if len(result)!=1:
        raise ValueError('无法确定部件所属分支')
    return result[0]


def _draw(mesh,flying):
    kind = mesh['kind']
    if kind is None or kind in model3d.MAT_SKIP or mesh['group']=='skip':
        return False
    stages = {n.upper() for n in mesh['path']}
    if 'STAGE2' in stages:
        return False
    if kind==model3d.MAT_JET:
        return flying and 'STAGE1' in stages
    return True


def packet(selections:list[dict],colours:dict,flying:bool):
    """Return selected meshes and the search adapter's flight emitter evidence."""
    if not isinstance(selections,list) or not isinstance(colours,dict) or type(flying) is not bool:
        raise ValueError('预览参数无效')
    if not selections:
        return dict(batches=[],flightEmitters=[],centers=[])
    pairs,paths = _selection(selections)
    flight_meshes = _meshes(pairs,True)
    emitters = emit.flight(flight_meshes)
    meshes = flight_meshes if flying else _meshes(pairs,False)
    batches = []
    images = {}
    for mesh in meshes:
        if not _draw(mesh,flying):
            continue
        glow = mesh['kind'] in model3d.MAT_GLOW
        rgb,channels = _paint(mesh,colours,images,glow)
        batches.append(dict(path=_owner(mesh,paths),material=gamefiles.norm(mesh['material']).split('/')[-1].upper(),
                            glow=glow,positions=_encode(mesh['positions'],'<f4'),
                            indices=_encode(mesh['indices'],'<u4'),colors=_encode(rgb,'u1'),
                            channels=channels))
    return dict(batches=batches,flightEmitters=list(emitters),centers=list(emitters.values()))


@lru_cache(1)
def option_kinds():
    """Classify real scene nodes as empty, linked or direct, by native option ID."""
    options = {oid for ids in generator.all_parts(appearance.SHIP).values() for oid in ids}
    trunc = sorted((o for o in options if len(o)>=model3d._TRUNC_LEN),key=len,reverse=True)
    root = generator.ROOTS[appearance.SHIP].upper().replace('.DESCRIPTOR.MBIN','.SCENE.MBIN')
    scene = model3d._parsed(root)
    if not scene:
        raise ValueError('找不到拦截机场景')
    known = {}
    direct = set()
    def visit(node,owner,depth):
        typ,name,_,attrs,children = node
        if depth>12 or model3d._hidden(typ,name,attrs):
            return
        oid = model3d._canon(name.upper(),options,trunc)
        if oid in options:
            owner = oid
            empty = typ=='LOCATOR' and not children
            known[oid] = known.get(oid,True) and empty
        if typ=='MESH' and owner and attrs.get('HASH') and attrs.get('LODLEVEL','0')=='0':
            suffix = model3d.LOD_SUFFIX.search(name)
            if (not suffix or suffix.group(1)=='0') and model3d.mat_class(attrs.get('MATERIAL',''))!='skip':
                direct.add(owner)
        if typ=='REFERENCE' and attrs.get('SCENEGRAPH'):
            sub = model3d._parsed(model3d._scene_path(attrs['SCENEGRAPH']))
            if sub:
                visit(sub[1],owner,depth+1)
        if typ not in ('COLLISION','LIGHT','EMITTER'):
            for child in children:
                visit(child,owner,depth)
    visit(scene[1],'',0)
    if options != set(known):
        raise ValueError('部件清单和原生场景不匹配')
    return {oid:('empty' if empty else 'direct' if oid in direct else 'linked')
            for oid,empty in known.items()}


def empty_ids():
    """Actual empty locator choices, regardless of the descriptor ID's spelling."""
    return {oid for oid,kind in option_kinds().items() if kind=='empty'}
