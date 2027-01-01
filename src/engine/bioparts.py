"""Native Living Ship catalogue, original slot identities and palette bindings.

Rolls use the unmodified game tree. LOD aliases collapse only after generation,
so e.g. a front limb with four mesh LODs keeps its original probability.
"""
from functools import lru_cache
from pathlib import Path
import sys

import coating
from shapes import generator as g, textures as tx

# Both the unpackaged worker and the desktop's isolated interpreter start with
# src/engine + src/adapters only. Import the same colour classifier as the UI.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from core.paint import profile
finally:
    sys.path.pop(0)

BODY, BELLY, CABIN = 'BioShip_Body', 'BioShip_Underbelly', 'BioShip_Cockpit'
_CHANNELS = {BODY:'机身', BELLY:'腹部', CABIN:'驾驶舱'}
_TEXTURE = 'textures/common/spacecraft/s-class/bioship.texture.mbin'
# Order here is the player's editing order. Names and aliases describe the
# current read-only build. No choice or parent path is added to the game tree.
_PARTS = {
    '_COCKPIT_': ('头型', {'A':'短头','B':'长头','B1':'中长头','C5':'冠型头'}),
    '_TOPHAT_': ('头冠', {'NULL':'无头冠','A2':'前冠'}),
    '_TOPMID_': ('背部装甲', {'NULL1':'无背甲','B3':'长背脊'}),
    '_TOPACC_': ('背鳍', {'A':'发光背鳍','NULL':'无背鳍'}),
    '_WINGS_': ('侧翼', {'NULL':'无侧翼','A':'短翼','B3':'长翼'}),
    '_FEET_': ('下肢', {'A':'长肢','B':'低位长肢','C':'短后肢','D':'前肢','E':'分体肢'}),
    '_BACKFEET_': ('后肢', {'NULL':'无后肢','A':'后肢'}),
    '_FRONTFEET_': ('分体前肢', {'NULL':'无前肢','B':'分体前肢'}),
    '_BACKPEDALS_': ('尾鳍', {'B':'无尾鳍','A1':'尾鳍'}),
    '_ENGINE_': ('喷口', {'AREF':'三喷','BREF':'单喷'}),
}
_HOLDER = '_COCKPITS_'


def _canonical(raw):
    oid = g.stored_id(raw)
    return '_TOPACC_NULL' if oid=='_TOPACC_NULL1' else oid


@lru_cache(1)
def _tree():
    return g.load_descriptor(g.resolve_root('living'))


@lru_cache(1)
def _groups():
    """Collapse identical LOD branches and the non-editable cockpit holder."""
    found = {}

    def visit(groups, required):
        for node in groups:
            slot = node['type']
            if slot == _HOLDER:
                if [o['id'] for o in node['opts']] != ['_COCKPITS_1']:
                    raise ValueError('生物飞船固定节点已变化')
            else:
                choices = {_canonical(o['id']) for o in node['opts'] if g.option_weight(o)}
                if slot not in _PARTS or choices != {slot + tag for tag in _PARTS[slot][1]}:
                    raise ValueError('生物飞船部件集合已变化')
                if found.setdefault(slot,required) != required:
                    raise ValueError('生物飞船分支关系已变化')
            for option in node['opts']:
                child = required if slot==_HOLDER else {**required, slot:_canonical(option['id'])}
                for nodes in option['kids']:
                    visit(nodes,child)
                for scene in option['refs']:
                    sub = g.ref_to_descriptor(scene)
                    if sub:
                        visit(g.load_descriptor(sub),child)

    visit(_tree(), {})
    if set(found) != set(_PARTS):
        raise ValueError('缺少生物飞船部件')
    rows = []
    for slot,(name,labels) in _PARTS.items():
        options = [dict(optionId=slot+tag,name=title,empty=tag.startswith('NULL') or slot+tag=='_BACKPEDALS_B')
                   for tag,title in labels.items()]
        if slot=='_TOPACC_':
            for option in options:
                if option['empty']:
                    option['note']='实测样本未见无背鳍，建议只预览。'
        rows.append(dict(path=slot,name=name,options=options,kind='part',requires=found[slot],
                         required=not any(o['empty'] for o in options)))
    return rows


def _slot_name(path, choice):
    return _PARTS[path][1][choice[len(path):]]


def _shape(chosen):
    # Record the actual subparts when describing split feet.
    summary = []
    pairs = []
    for row in _groups():
        path = row['path']
        if all(chosen.get(parent)==part for parent,part in row['requires'].items()):
            oid = chosen[path]
            pairs.append(dict(path=path,optionId=oid))
            name = _slot_name(path,oid)
            if not name.startswith('无') and oid != '_FEET_E':
                summary.append(name)
    if len(pairs)!=len(chosen):
        raise ValueError('部件和父级分支不匹配')
    return dict(selections=pairs,summary=' · '.join(summary))


def structure(seed):
    raw = g.describe(_tree(),seed)['selections']
    chosen = {s['path'].split('/')[-1]:_canonical(s['optionId']) for s in raw}
    if len(chosen)!=len(raw) or chosen.pop(_HOLDER)!='_COCKPITS_1':
        raise ValueError('生物飞船生成路径不一致')
    return _shape(chosen)


@lru_cache(1)
def _palette_rows():
    rows = []
    for path,name in _CHANNELS.items():
        p = tx.PALETTE_NAMES.index(path)
        palette,mode = tx.palettes()[p]
        choices = sorted({tx._norm(mode,i) for i in range(len(palette))})
        swatches = coating.palette_swatches(p)
        options = []
        for i in choices:
            info = profile(swatches[i])
            label = info['label']
            # Dark orange in the shell palette reads as brown at this lightness.
            hue, sat, value = info['hsv']
            if 16<=hue<=40 and sat>=30 and value<65:
                label = '暗棕褐' if value<40 else '棕褐'
            options.append(dict(optionId=str(i),name=f'{label} · {i:02}',tone=label,index=i,
                                family=info['family'],rgb=info['rgb'],hex=info['hex'],empty=False))
        rows.append(dict(path=path,name=name,kind='colour',requires={},options=options,required=True))
    return rows


@lru_cache(1)
def _swatches():
    return {r['path']:{o['optionId']:tuple(o['rgb']) for o in r['options']} for r in _palette_rows()}


def rgb(path, option_id):
    return _swatches()[path][option_id]


@lru_cache(1)
def _recipe():
    # All BioShip material samplers use this same list. The merged probabilities
    # are averages, hence no scene, mesh or archive access per candidate.
    merged = tx.merge([tx.texture_list(_TEXTURE)])
    bindings = {(layer['name'],opt['name']):tx.PALETTE_NAMES[opt['palette']]
                for layer,_,choices in merged for opt,_ in choices if opt['alt']==0}
    if bindings != {('OVERLAY','1'):BODY,('OVERLAY','2'):BODY,('FLESH',''):BODY,
                    ('SKIN','1'):BELLY,('BASEU','2'):BODY,('BASEU','3'):CABIN}:
        raise ValueError('生物飞船材质与色板绑定已变化')
    return merged


def texture_choices(seed):
    return {layer['name']:opt['name'] for layer,opt in tx.pick(_recipe(),seed,None) if opt is not None}

# The palette generator stores x = low + 2^32 * carry. One step replaces it
# with K*low + carry, congruent to K*x modulo K*2^32 - 1. After two or more
# steps x lies in [1, modulus] (initial low is never zero). Preserve the
# upper endpoint, which has residue zero and is itself a fixed point.
_MODULUS = (tx.K << 32) - 1
_PREFIX = pow(tx.K, 52 * 10, _MODULUS)


def _tail(seed):
    # The first 52 palettes each consume five pairs of draws. Duplicate-colour
    # retries adjust the index only and cannot change the state.
    low,carry = tx._state(seed)
    packed = ((low | (carry << 32)) * _PREFIX) % _MODULUS or _MODULUS
    state = [packed & 0xFFFFFFFF, packed >> 32]
    _, next_state = tx._child(state)
    grass = tx._state(tx._child(next_state)[0])
    for _ in range(10):
        tx._step(grass)
    return tx._state(tx._child(grass)[0])


def paint(seed):
    tail = _tail(seed)
    colours = {}
    for p,path in enumerate(_CHANNELS,52):
        if tx.PALETTE_NAMES[p]!=path:
            raise ValueError('生物飞船色板次序已变化')
        colours[path] = str(tx._palette(tx.palettes(),p,tail,n=1)[1][0])
        for _ in range(8):
            tx._step(tail)
    return dict(colours=colours,cockpitVisible=texture_choices(seed).get('BASEU')=='3')


def appearance(seed):
    return dict(structure(seed),**paint(seed))


@lru_cache(1)
def _available():
    return {r['path']:{o['optionId'] for o in r['options']} for r in _groups()}


def _checked(selections,colours):
    if not isinstance(selections,list) or len(selections)>len(_PARTS):
        raise ValueError('部件格式无效')
    chosen = {}
    for item in selections:
        if not isinstance(item,dict) or set(item)!={'path','optionId'}:
            raise ValueError('部件格式无效')
        path, oid = item['path'], item['optionId']
        if (not isinstance(path,str) or not isinstance(oid,str) or path in chosen
                or oid not in _available().get(path,())):
            raise ValueError('未识别或重复的生物飞船部件')
        chosen[path] = oid
    if not isinstance(colours,dict) or not all(isinstance(v,str) and v in _swatches().get(k,{})
                                                for k,v in colours.items()):
        raise ValueError('未识别的生物飞船色号')
    return chosen


def validate(selections,colours):
    """Rendering requires a complete design. Only editing can supply defaults."""
    chosen = _checked(selections,colours)
    if set(colours)!=set(_CHANNELS):
        raise ValueError('缺少生物飞船色板')
    try:
        return _shape(chosen)['selections'],colours
    except KeyError:
        raise ValueError('缺少生物飞船部件') from None


def design(selections,colours):
    chosen = _checked(selections,colours)
    active = {}
    for row in _groups():
        path = row['path']
        if all(active.get(k)==v for k,v in row['requires'].items()):
            active[path] = chosen.get(path,row['options'][0]['optionId'])
    return dict(_shape(active),colours={BODY:'38',BELLY:'54',CABIN:'4',**colours})


def _preset(name, parts, colours):
    return dict(design([dict(path=path,optionId=path+suffix) for path,suffix in parts.items()],
                       dict(zip(_CHANNELS,colours,strict=True))), name=name)


@lru_cache(1)
def catalogue():
    _recipe()
    return dict(rows=_groups()+_palette_rows(),presets=[
        dict(design([],{}),name='银灰短头'),
        _preset('棕褐长头',dict(_COCKPIT_='B',_TOPMID_='B3',_TOPACC_='A',_WINGS_='A',
                                _FEET_='C',_ENGINE_='BREF'),('50','16','4')),
        _preset('赤甲长翼',dict(_COCKPIT_='C5',_TOPHAT_='A2',_TOPACC_='A',_WINGS_='B3',
                                _FEET_='E',_FRONTFEET_='B',_BACKPEDALS_='A1'),('16','2','1')),
    ])
