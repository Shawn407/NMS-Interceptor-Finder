"""In-memory Sentinel material catalogue and CPU preview for the private adapter.

The layer order, paint channels, sampler paths and colours are read from this
installation. Recolouring retains native shading, but is not the engine shader.
Callers must treat returned PIL images as read-only. DDS pixels are top-down:
sample x = floor(frac(u)*width), y = floor(frac(v)*height), with no Y flip.
"""
from __future__ import annotations

import functools
import threading
from io import BytesIO

import numpy as np
from hgpaktool import HGPAKFile
from PIL import Image
from PIL.DdsImagePlugin import DdsImageFile

import banks
from shapes import textures as tx
from shapes.gamefiles import array, vstr

_TEXTURE_LIST = 'textures/common/robots/sentinelproc.texture.mbin'
_NAME = 'SENTINELPROC'
_LOCK = threading.RLock()
_TITLES = {'BASE':'基础纹理', 'OVERLAY':'机身覆盖层', 'FIXED':'固定细节'}
_CHANNELS = {'Primary':'主漆', 'Alternative1':'副漆'}
_ZONE = {'BASE':'基础漆面', 'OVERLAY':'机身与机翼覆盖层', 'FIXED':'机身与机翼固定细节'}


@functools.lru_cache(1)
def _layers():
    data = tx.texture_list(_TEXTURE_LIST)
    if not data:
        raise ValueError('找不到机身材质清单')
    ordered = []
    for layer, _, options in tx.merge([data], tx.USE_SENTINEL):
        valid = tuple(o for o,_ in options if o['weight']>0 and o['texture'])
        if layer['prob']>0 and valid:
            ordered.append((layer['name'],valid))
    if {name for name,_ in ordered} != {'BASE','OVERLAY','FIXED'}:
        raise ValueError('机身材质层已变化')
    return tuple(ordered)


def _path(layer):
    return _NAME+'.'+layer


def _channel(option):
    if option['alt']==7:
        return None
    if option['palette']!=tx.PAINT or option['alt'] not in (0,1):
        raise ValueError('本机出现了尚未支持的涂装通道')
    return tx.ALT_NAMES[option['alt']]


def _paint_key(channel):
    return tx.PALETTE_NAMES[tx.PAINT]+'.'+channel


@functools.lru_cache(8)
def palette_swatches(index):
    """Native palette with exactly the index normalisation used by the renderer."""
    colours, mode = tx.palettes()[index]
    return tuple(tuple(int(x) for x in np.rint(np.clip(colours[tx._norm(mode,i)][:3],0,1)*255))
                 for i in range(len(colours)))


def _swatches():
    return palette_swatches(tx.PAINT)


def _binding(layer,channel,index):
    return dict(optionId=str(index), palette=tx.PALETTE_NAMES[tx.PAINT], channel=channel,
                index=index, material=_path(layer), regions=[_ZONE[layer]])


def nodes():
    """Colour roots for core.catalogue.expand. Index IDs are zero based."""
    result = []
    for layer,options in _layers():
        choices = []
        for opt in options:
            channel = _channel(opt)
            choice = dict(optionId=opt['name'], name=_TITLES[layer]+' '+opt['name'],
                          materialOnly=True, material=_path(layer), regions=[_ZONE[layer]])
            if channel:
                choice['paintChannel'] = _paint_key(channel)
            choices.append(choice)
        result.append(dict(id=_path(layer), name=_TITLES[layer], kind='colour', options=choices))
    for layer,options in _layers():
        for channel in dict.fromkeys(_channel(o) for o in options):
            if not channel:
                continue
            palette_options = []
            for index,rgb in enumerate(_swatches()):
                code = '#%02X%02X%02X'%rgb
                palette_options.append(dict(_binding(layer,channel,index),name=f'{index:02d} · {code}',
                                            rgb=list(rgb),hex=code))
            compatible = [o['name'] for o in options if _channel(o)==channel]
            result.append(dict(id=_paint_key(channel),name=_CHANNELS[channel],kind='colour',
                               activeWhen={_path(layer):compatible},options=palette_options))
    return result


@functools.lru_cache(1)
def _sentinel_layers():
    """Only use the shortcut if every procedural material shares one recipe."""
    root = tx.ROOTS['sentinel'].upper().replace('.DESCRIPTOR.MBIN', '.SCENE.MBIN')
    materials = tx.scene_materials(root, lambda name: True)
    recipes = {tuple(tx.material_lists(m).items()) for m in materials if tx.material_lists(m)}
    if len(recipes) != 1:
        return None
    recipe, = recipes
    if len(recipe) != 1 or recipe[0][0].lower() != _TEXTURE_LIST:
        return None
    return tx.merge([tx.texture_list(_TEXTURE_LIST)] * recipe[0][1], tx.USE_SENTINEL)


@functools.lru_cache(1)
def prepare():
    """Resolve all material samplers and static bindings before scanning."""
    recipe = _sentinel_layers()
    if not recipe:
        raise ValueError('当前游戏的机身材质清单不匹配')
    allowed = {}
    bindings = {}
    for layer, options in _layers():
        allowed[_path(layer)] = frozenset(o['name'] for o in options)
        for opt in options:
            channel = _channel(opt)
            if channel:
                bindings[_paint_key(channel)] = (
                    opt['alt'], tuple(_binding(layer, channel, i) for i in range(len(_swatches()))))
    if not bindings:
        raise ValueError('缺少涂装通道')
    return recipe, allowed, bindings, tx.palettes()


def pick(seed:int, *, verify=False):
    """Search uses only resident tables. The full traversal is a test oracle."""
    if type(seed) is not int or not 0<=seed<1<<64:
        raise ValueError('种子超出范围')
    recipe, allowed, bindings, palettes = prepare()
    if verify:
        layers = tx.ship_look(seed,'sentinel')['textures']
        choices = {_path(v['layer']):v['option'] for v in layers if v['list']==_NAME}
        indices = tx.palette_table(seed)[tx.PAINT][1]
    else:
        # Five draws per palette, two steps per draw. Duplicate colours only
        # advance the index. Sentinel uses the first two entries, in order.
        state = tx._state(seed)
        for _ in range(tx.PAINT * 10):
            tx._step(state)
        indices = tx._palette(palettes, tx.PAINT, state, n=2)[1]
        choices = {_path(layer['name']): opt['name'] for layer,opt in tx.pick(recipe,seed,None)
                   if opt is not None}
    if any(choices.get(path) not in names for path,names in allowed.items()):
        raise ValueError('未能确认材质选项')
    for path,(slot,table) in bindings.items():
        choices[path] = table[indices[slot]]
    return choices


@functools.lru_cache(96)
def _sampler(material):
    if not material.startswith('models/common/spacecraft/') or not material.endswith('.material.mbin'):
        return None
    if not banks.exists(material):
        return None
    b = banks.read(material)
    _,_,layout,sampler = tx._scene_layouts()
    if not layout.matches(b):
        return None
    base,n = array(b,0x20+layout.off('Samplers'))
    if not n:
        return None
    first = banks.norm(vstr(b,base+sampler.off('Map')))
    if not first.startswith('textures/') or not first.endswith('.dds'):
        return None
    procedural = any(banks.norm(path)==_TEXTURE_LIST for path in tx.material_lists(material))
    return first,procedural


@functools.lru_cache(1)
def _images():
    result = {}
    for group in ('TexRobots','TexSpacecraft','TexMisc','TexSpace'):
        try:
            path = banks.installed('GAMEDATA/PCBANKS/NMSARC.'+group+'.pak')
            pack = banks.stack.enter_context(HGPAKFile(path))
        except FileNotFoundError:
            continue
        for name in pack.filenames:
            rel = banks.norm(name)
            if rel.startswith('textures/') and rel.endswith('.dds'):
                result[rel] = (pack,name)
    return result


def _read_image(rel):
    pair = _images().get(banks.norm(rel))
    if not pair:
        return None
    pack,name = pair
    data = next(pack.extract(filters=[name]),None)
    if not data or data[0]!=name or data[1][:4]!=b'DDS ':
        return None
    with DdsImageFile(BytesIO(data[1])) as src:
        if src.width*src.height > 16_777_216:
            return None
        return src.convert('RGBA')


def _id(value):
    return str(value['optionId']) if isinstance(value,dict) else str(value)


def _recipe(colours):
    selected = []
    for name,choices in reversed(_layers()):
        layer = _path(name)
        key = _id(colours.get(layer,choices[0]['name']))
        opt = next((row for row in choices if row['name']==key),None)
        if opt is None:
            raise ValueError('材质选项已失效')
        channel = _channel(opt)
        colour = None
        if channel:
            value = colours.get(_paint_key(channel))
            if value is not None:
                index = int(_id(value))
                if not 0<=index<len(_swatches()):
                    raise ValueError('色板索引已失效')
                if isinstance(value,dict):
                    expected = _binding(name,channel,index)
                    if any(value.get(k)!=v for k,v in expected.items()):
                        raise ValueError('色板绑定不匹配')
                colour = _swatches()[index]
        selected.append((opt['texture'],colour))
    return tuple(selected)


def _tint(src,rgb):
    """CPU preview using source luminance variations and the selected swatch."""
    alpha = src.getchannel('A')
    tone = src.convert('L')
    counts = tone.histogram(mask=alpha)
    # The most common lit tones approximate the diffuse paint reference.
    # Preserve source variations on both sides, including scratches.
    counts[0] = 0
    reference = max(1,int(np.searchsorted(np.cumsum(counts),sum(counts)*0.75)))
    ramp = np.arange(256,dtype=float)
    shade = np.minimum(1,ramp/reference)
    shine = np.maximum(0,ramp-reference)/max(1,255-reference)
    channels = []
    for c in rgb:
        lut = np.rint(c*shade+(255-c)*shine).clip(0,255).astype(int).tolist()
        channels.append(tone.point(lut))
    return Image.merge('RGBA',(*channels,alpha))


@functools.lru_cache(maxsize=6)
def _surface(first,recipe):
    if not recipe:
        return _read_image(first)
    result = None
    for rel,rgb in recipe:
        image = _read_image(rel)
        if image is None:
            return None
        if rgb is not None:
            image = _tint(image,rgb)
        if result is None:
            result = image.convert('RGB')
        else:
            if result.size!=image.size:
                return None
            result.paste(image,(0,0),image.getchannel('A'))
    return result


def surface(material:str,colours:dict):
    """Resolved PIL image, or None for a missing/unsupported sampler. Never saves."""
    if not material or not isinstance(material,str) or not isinstance(colours,dict):
        return None
    with _LOCK:
        try:
            sampler = _sampler(banks.norm(material))
            if not sampler:
                return None
            first,procedural = sampler
            recipe = _recipe(colours) if procedural else ()
            return _surface(first,recipe)
        except (OSError,KeyError,ValueError,TypeError,SyntaxError,NotImplementedError):
            return None
