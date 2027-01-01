"""Colour labels for the exact 8-bit swatches used by the local renderer.

Palette index, channel and material remain the identity of a search condition.
Lab and HSV below describe the preview's unlit sRGB swatch. Neither lighting
nor a fixed dark panel is evidence of a black paint channel.
"""
from colorsys import rgb_to_hsv
from functools import lru_cache
from math import hypot

PRIMARY = 'Paint.Primary'
SECONDARY = 'Paint.Alternative1'
OVERLAY = 'SENTINELPROC.OVERLAY'
BASE = 'SENTINELPROC.BASE'
FIXED = 'SENTINELPROC.FIXED'

# Descriptive boundaries for players. They never quantise RGB or change native
# swatch IDs. Keep one hue partition for both option names and family filters.
_HUES = ((12,'红'), (40,'橙'), (67,'黄'), (165,'绿'), (194,'青'), (252,'蓝'),
         (292,'紫'), (345,'粉'), (361,'红'))


def _lab(rgb):
    """CIE L*a*b* from sRGB (D65, 2° observer)."""
    def linear(v):
        c = v / 255
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4

    def f(t):
        delta = 6/29
        return t ** (1/3) if t > delta ** 3 else t / (3*delta**2) + 4/29

    r, g, b = map(linear, rgb)
    x = f((.4124564*r + .3575761*g + .1804375*b) / .95047)
    y = f(.2126729*r + .7151522*g + .0721750*b)
    z = f((.0193339*r + .1191920*g + .9503041*b) / 1.08883)
    return 116*y - 16, 500*(x-y), 200*(y-z)


def _label(rgb, h, s, light, chroma):
    if max(rgb) == 0:
        return '纯黑', '黑色系'
    # Near the origin Lab alone flattens very dark hues. A charcoal swatch
    # must also be relatively neutral, even when its absolute spread is small.
    if light <= 18 and s <= .10 and chroma <= 2.8 and max(rgb)-min(rgb) <= 4:
        return '炭黑', '黑色系'
    if light >= 80 and s < .12 and chroma <= 10:
        return ('雪白' if light > 94 else '银白'), '白色系'
    if s < .12 and chroma <= 5:
        return ('深灰' if light < 50 else '灰色'), '灰色系'
    hue = next(name for limit,name in _HUES if h < limit)
    if light < 50:
        label = '暗'+hue
    elif s < .27 or light > 78:
        label = ('浅' if light >= 65 else '灰')+hue
    else:
        label = hue+'色'
    return label, hue+'色系'


@lru_cache(maxsize=512)
def _measure(rgb):
    h, s, v = rgb_to_hsv(*(x / 255 for x in rgb))
    h *= 360
    lab = _lab(rgb)
    label, family = _label(rgb,h,s,lab[0],hypot(*lab[1:]))
    return '#%02X%02X%02X'%rgb, (h,s*100,v*100), lab, label, family


def profile(rgb):
    """Shared across palettes. HSV uses degrees and percent. Lab is D65."""
    if (not isinstance(rgb,(tuple,list)) or len(rgb)!=3 or
            any(type(v) is not int or not 0 <= v <= 255 for v in rgb)):
        raise ValueError('原生色板需要三个 0 至 255 的整数')
    code, hsv, lab, label, family = _measure(tuple(rgb))
    return dict(rgb=list(rgb), hex=code, hsv=[round(v,2) for v in hsv],
                lab=[round(v,2) for v in lab], label=label, family=family)


def colour_family(row, option):
    if option.get('rgb') is not None:
        return profile(option['rgb'][:3])['family']
    if row['path']==OVERLAY and any(o.get('paintChannel') for o in row['options']):
        return '启用副漆' if option.get('paintChannel') else '不启用副漆'
    return row['name']


def visibility(overlay_id):
    """Interpret the verified Sentinel texture stack, independently of RGB."""
    key = str(overlay_id)
    if key not in ('1','2','3','4'):
        raise ValueError('未知机身覆盖层')
    return {PRIMARY: {'1':'隐藏','3':'局部'}.get(key,'显示'),
            SECONDARY: '显示' if key=='4' else '隐藏', FIXED:'固定'}


def annotate_sentinel(rows):
    """Only enable visibility checks on the known native channel layout."""
    paths = {r['path']:r for r in rows if r['kind']=='colour'}
    layers = paths.get(OVERLAY,{}).get('options',())
    if ({o['optionId']:o.get('paintChannel') for o in layers}
            != {'1':None, '2':None, '3':None, '4':SECONDARY}
            or paths.get(PRIMARY,{}).get('activeWhen') != {BASE:['1']}
            or paths.get(SECONDARY,{}).get('activeWhen') != {OVERLAY:['4']}):
        raise ValueError('原生涂装通道已变化，请检查游戏构建')
    for o in layers:
        o['paintVisibility'] = visibility(o['optionId'])
