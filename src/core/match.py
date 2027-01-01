"""Evidence is explicit. Missing fields never prove absence."""
from hashlib import sha256
import json
import re


NAMES = {
    'landing.tank':'坦克腿','landing.basic':'细腿','wing.longFlipWithFin':'加长折叠翼与翼鳍',
    'wing.upperSurface':'上翼面','wing.lowerSurface':'下翼面','slot.lowerV':'V 分支下翼槽',
    'wing.skirt':'裙翼','body.spine':'背脊','body.topFlap':'顶部小翼','skirt.heavy':'重装侧裙',
    'eye.single':'独眼','jaw.twinFang':'双牙','hull.black':'黑色机身',
}


def _colour_identity(value):
    if isinstance(value,str) and value:
        return value
    if not isinstance(value,dict):
        return None
    labels=tuple(value.get(k) for k in ('optionId','palette','channel','material'))
    index=value.get('index')
    regions=value.get('regions')
    if (not all(isinstance(s,str) and s for s in labels) or type(index) is not int or index<0
            or not isinstance(regions,(list,tuple)) or not regions
            or not all(isinstance(r,str) and r for r in regions)):
        return None
    return (*labels,index,tuple(sorted(set(regions))))


def same_colour(a,b):
    identity=_colour_identity(a)
    return identity is not None and identity==_colour_identity(b)


def colour_key(path,value):
    """Keep native texture IDs readable. A bound swatch requires complete evidence."""
    identity=_colour_identity(value)
    if identity is None:
        return None
    if isinstance(identity,str):
        return path+'='+identity
    # Bound the filter token independently of the number of linked surfaces.
    # All original fields remain in design.colours and on each verified hit.
    canonical=json.dumps(identity,separators=(',',':')).encode('ascii')
    return 'colour:'+path+'='+sha256(canonical).hexdigest()


_RETIRED_JET = re.compile(r'jets\.[0-9]+').fullmatch


def effective_rule(rule):
    """Project a saved filter onto supported evidence without mutating old files."""
    result = rule
    for field in ('must', 'exclude', 'absentGroups', 'prefer'):
        entries = rule.get(field, ())
        if field == 'prefer':
            kept = [item for item in entries if not _RETIRED_JET(item['id'])]
        else:
            kept = [key for key in entries if not _RETIRED_JET(key)]
        if len(kept) < len(entries):
            if result is rule:
                result = rule.copy()
            result[field] = kept
    return result


def conflicts(rule):
    rule=effective_rule(rule)
    must=set(rule['must'])
    empty=set(rule['absentGroups'])
    no=set(rule['exclude']) | empty
    errors=[]
    implied=set(must)
    if 'landing.tank' in must:
        implied.add('slot.lowerV')
    if 'wing.longFlipWithFin' in must:
        implied.add('wing.upperSurface')
    for k in sorted(implied & no):
        errors.append(NAMES.get(k,k)+' 同时要求存在和排除或为空')
    exclusive=[{'landing.tank','landing.basic'},{'landing.tank','wing.lowerSurface'},
               {'landing.basic','wing.lowerSurface'}]
    for path in {k.rsplit('=',1)[0] for k in must if '=' in k}:
        exclusive.append({k for k in must if k.startswith(path+'=')})
    for group in exclusive:
        if len(group & must)>1:
            errors.append('不能同时选择 '+'、'.join(NAMES.get(k,k) for k in sorted(group & must)))
    return errors


def unresolved(rule,known):
    rule=effective_rule(rule)
    hard=set(rule['must']+rule['exclude']+rule['absentGroups'])
    return sorted(hard-set(known))


def missing_hard(rule,data):
    return list(dict.fromkeys(key for key,value,_ in _hard(rule,data) if value is None))


# Semantic selectors are full paths. Repeated slot names (_WINGS1_,
# _CARRIAGE_, _LIGHTS_, etc.) belong to different mounts.
_V='_WINGS_/_WINGS_V/'
_H='_WINGS_/_WINGS_H/_WINGS1_'
_B='_WINGS_/_WINGS_B/_CARRIAGE_'
_BF=_H+'/_WINGS1_BF/_WINGS1_'
_TF=_H+'/_WINGS1_TF/_WINGS1H_'
_TRUNK=_B+'/_CARRIAGE_A/_FRONTTIPS_/_FRONTTIPS_NULL/'
_NW=_B+'/_CARRIAGE_B/'
_V_EXTRA=_V+'_WINGSO_/_WINGSO_OFLIP/_VAR_/_VAR_1/_EXTRAWINGS_'
_B_EXTRA=_NW+'_NWTOP_/_NWTOP_FLIP/_VAR_/_VAR_AA/_EXTRAWINGS_'
_LIGHT='_SKIRT_/_SKIRT_B/'
_NOSE='_SKIRT_/_SKIRT_A/_AFRONT_'
_GRILL=_NOSE+'/_AFRONT_SNOUT2/_GRILL_'
_TEETH=_GRILL+'/_GRILL_SNOUT22/_TEETH_'
_EYE_B='_PIT_/_PIT_B/_LIGHTS_'
_EYE_C='_PIT_/_PIT_C/_LIGHTS_'


# Only for legacy ID lists that have no native paths or descriptor rows.
# Use exact IDs for ambiguous mounts. Do not assign a part to a slot merely
# because it has a similar name, or treat an unknown ID as an empty part.
_LEGACY={}
for _path,_tags in (
    ('_WINGS_','V H B'),(_V+'_WINGSO_','NULL OFLIP OTOP CTOP'),(_V+'_WINGSU_','NULL LEGS OBOT CBOT'),
    (_V_EXTRA,'NULLQ TOPS4Q'),(_B_EXTRA,'NULLZZ TOPS4ZZ'),
    (_H,'NULL O C TF BF'),(_BF,'OBOT CBOT'),(_TF,'OTOP CTOP'),
    (_BF+'/_WINGS1_OBOT/_WINGS1B_','NULL CLOSEDTOP'),
    (_BF+'/_WINGS1_CBOT/_WINGS1C_','NULL OPENTOP'),
    (_TF+'/_WINGS1H_OTOP/_WINGS1H_','NULL CLOSEDBOT'),
    (_TF+'/_WINGS1H_CTOP/_WINGS1H_','NULL1 OPENBOT'),
    (_B,'A B'),(_TRUNK+'_TRUNKTOP_','NULL A B'),(_TRUNK+'_TRUNKBOT_','NULL A B'),
    (_NW+'_NWTOP_','FLIP FULL HALF CARRIAGE'),(_NW+'_NWBOT_','FULL HALF CARRIAGE'),
    ('_PIT_','A B C'),(_EYE_B,'NULL1 A1 B1 C1 D1 E1 F1 G1 H1 I1 J2 G8'),
    (_EYE_C,'NULL A B C D E F G H I J'),('_TOPFLAP_','A NULL'),
    ('_SKIRT_','A B'),(_LIGHT+'_ENGINE_','A NULL2'),(_LIGHT+'_SKIRTWINGS_','A NULL'),
    (_NOSE,'SNOUT1 SNOUT2'),(_GRILL,'NULL1 SNOUT10S3 SNOUT3 SNOUT11 SNOUT10S6 SNOUT22'),
    (_TEETH,'A B C D')):
    for _tag in _tags.split():
        _LEGACY[_path.rsplit('/',1)[-1]+_tag]=_path
_LEGACY_PATHS=frozenset(_LEGACY.values())

# Empty is about the visible mount even when the candidate took another
# legal branch. A V bottom slot also carries tank legs, unlike a lower blade.
EMPTY_GROUPS={
    '_WINGSO_NULL':('wing.upperSurface',),'_WINGSU_NULL':('wing.lowerSurface','slot.lowerV'),
    '_WINGS1_NULL':('wing.upperSurface','wing.lowerSurface'),
    '_WINGS1B_NULL':('wing.upperSurface',),'_WINGS1C_NULL':('wing.upperSurface',),
    '_WINGS1H_NULL':('wing.lowerSurface',),'_WINGS1H_NULL1':('wing.lowerSurface',),
    '_TRUNKTOP_NULL':('wing.upperSurface',),'_TRUNKBOT_NULL':('wing.lowerSurface',),
    '_EXTRAWINGS_NULLQ':('wing.longFlipWithFin',),'_EXTRAWINGS_NULLZZ':('wing.longFlipWithFin',),
    '_TOPFLAP_NULL':('body.topFlap',),'_ENGINE_NULL2':('body.spine',),'_SKIRTWINGS_NULL':('wing.skirt',)
}
_VISIBLE={_LEGACY[k]:values for k,values in EMPTY_GROUPS.items()}


class _Catalogue:
    """Lookup tables for one installed descriptor tree, shared by its readers."""
    def __init__(self, rows):
        self.parts={r['path']:r for r in rows if r.get('kind','part')=='part'}
        self.options={p:{o['optionId']:o for o in r['options']} for p,r in self.parts.items()}
        self.keys={p:tuple((oid,'part:'+p+'='+oid) for oid in choices)
                   for p,choices in self.options.items()}
        self.channels=[r for r in rows if r.get('kind')=='colour' and r.get('activeWhen')]
        self.switches={r['path']:{o['optionId']:o['paintVisibility'] for o in r['options']
                                   if o.get('paintVisibility')}
                       for r in rows if r.get('kind')=='colour' and
                       any(o.get('paintVisibility') for o in r.get('options',()))}


def prepare_catalogue(rows):
    if isinstance(rows,_Catalogue):
        return rows
    return _Catalogue(tuple(rows or ()))


def _parts(row,index,f):
    """Resolve explicit empty, physical, unreachable and indeterminate slots."""
    catalogue=index.parts
    selected={}
    invalid=set()
    def add(path,oid):
        if not oid or selected.setdefault(path,oid)!=oid:
            invalid.add(path)
    for item in row.get('selections') or ():
        if isinstance(item,dict) and item.get('path'):
            add(item['path'],item.get('optionId'))
    parts=set(row.get('parts') or ())
    if catalogue:
        # A flat list alone can locate only an unambiguous option. With both
        # records present check agreement, never silently repair stale paths.
        if selected:
            if 'parts' in row:
                invalid.update(p for p,v in selected.items() if v not in parts)
                unmatched=parts-set(selected.values())
                if unmatched:
                    invalid.update(p for p,r in catalogue.items()
                                   if any(o['optionId'] in unmatched for o in r['options']))
        else:
            paths={}
            for p,r in catalogue.items():
                for o in r['options']:
                    oid=o['optionId']
                    if oid in parts:
                        paths[oid]=p if oid not in paths else None
            for oid,p in paths.items():
                if p:
                    add(p,oid)
    else:
        for oid in parts:
            if oid in _LEGACY:
                add(_LEGACY[oid],oid)
    # None means missing/conflicting. The empty string means the slot is
    # inaccessible, or a legal empty choice was explicitly observed.
    slots={}
    if catalogue:
        f['resolvedCatalogue']=True
        options=index.options
        invalid.update(p for p,v in selected.items() if v not in options.get(p,{}))
        for p,r in catalogue.items():
            requires=r.get('requires',{})
            chosen=selected.get(p)
            disabled=any(k not in invalid and k in selected and selected[k]!=v for k,v in requires.items())
            unknown=(p in invalid or (disabled and p in selected) or
                     (not disabled and (not chosen or any(k not in selected or k in invalid for k in requires))))
            for oid,key in index.keys[p]:
                f[key]=None if unknown else (not disabled and chosen==oid)
            if unknown:
                slots[p]=None
            elif (disabled or options[p][chosen].get('empty',False)
                  or ('_NULL' in chosen and not options[p][chosen].get('linked'))):
                slots[p]=''
            else:
                slots[p]=chosen
    else:
        for p,oid in selected.items():
            if p not in invalid:
                f['part:'+p+'='+oid]=True
        for p in _LEGACY_PATHS:
            oid=selected.get(p)
            if p in invalid:
                slots[p]=None
                continue
            # Legacy lists may omit intermediate fixed connectors. Only
            # selected alternative parents exclude a child.
            parent=p
            while '/' in parent:
                parent,required,_=parent.rsplit('/',2)
                if parent in invalid or (oid and parent in _LEGACY_PATHS and parent not in selected):
                    oid=None
                    break
                if parent in selected and selected[parent]!=required:
                    oid=None if oid else ''
                    break
            slots[p]='' if oid and '_NULL' in oid else oid
    return slots


def _semantic(slots):
    def present(path):
        value=slots.get(path)
        return None if value is None else bool(value)
    def is_id(path,identifier):
        value=slots.get(path)
        return None if value is None else value==identifier
    wing=slots.get('_WINGS_')
    pit=slots.get('_PIT_')
    if pit=='_PIT_B':
        eye=is_id(_EYE_B,'_LIGHTS_H1')
    elif pit=='_PIT_C':
        eye=is_id(_EYE_C,'_LIGHTS_H')
    else:
        eye=False if pit=='_PIT_A' else None
    upper=lower=basic=flip=None
    if wing=='_WINGS_V':
        upper=present(_V+'_WINGSO_')
        lower=present(_V+'_WINGSU_')
        basic=None if lower is None else not lower
        if is_id(_V+'_WINGSU_','_WINGSU_LEGS'):
            lower=False
        flip=present(_V_EXTRA)
    elif wing=='_WINGS_H':
        flip=False
        mount=slots.get(_H)
        if mount=='_WINGS1_BF':
            lower=present(_BF)
            other={'_WINGS1_OBOT':'/_WINGS1_OBOT/_WINGS1B_','_WINGS1_CBOT':'/_WINGS1_CBOT/_WINGS1C_'}
            if slots.get(_BF) in other:
                upper=present(_BF+other[slots[_BF]])
        elif mount=='_WINGS1_TF':
            upper=present(_TF)
            if slots.get(_TF):
                lower=present(_TF+'/'+slots[_TF]+'/_WINGS1H_')
        else:
            upper=lower=present(_H)
        basic=None if lower is None else not lower
    elif wing=='_WINGS_B':
        flip=present(_B_EXTRA)
        if slots.get(_B)=='_CARRIAGE_A':
            upper=present(_TRUNK+'_TRUNKTOP_')
            lower=present(_TRUNK+'_TRUNKBOT_')
        elif slots.get(_B)=='_CARRIAGE_B':
            upper=present(_NW+'_NWTOP_')
            lower=present(_NW+'_NWBOT_')
        # Even with both trunk surfaces empty, CARRIAGE_A has its own leg
        # armour, body and engine. It is not the bare landing assembly.
        if lower is not None:
            basic=False
    return {
        'landing.tank':is_id(_V+'_WINGSU_','_WINGSU_LEGS'),
        'landing.basic':basic,
        'wing.upperSurface':upper,'wing.lowerSurface':lower,
        'wing.longFlipWithFin':flip,'slot.lowerV':present(_V+'_WINGSU_'),
        'wing.skirt':present(_LIGHT+'_SKIRTWINGS_'),'body.spine':present(_LIGHT+'_ENGINE_'),
        'body.topFlap':present('_TOPFLAP_'),'skirt.heavy':is_id('_SKIRT_','_SKIRT_A'),
        'eye.single':eye,'jaw.twinFang':present(_TEETH)
    }


def evidence(row,rows=None):
    """Resolve descriptor evidence independently of display labels and presets."""
    f={}
    index=prepare_catalogue(rows)
    slots=_parts(row,index,f)
    f.update(_semantic(slots))
    for path,value in slots.items():
        occupied=None if value is None else bool(value)
        if value=='' and path in _VISIBLE:
            states=[f[k] for k in _VISIBLE[path]]
            occupied=True if True in states else None if None in states else False
        f['slot:'+path]=occupied
        f['empty:'+path]=None if occupied is None else not occupied
    if row.get('overlay') is not None:
        f['SENTINELPROC.OVERLAY='+str(row['overlay'])]=True
    for path,value in row.get('colours',{}).items():
        key=colour_key(path,value)
        if key is not None:
            f[key]=True
    # A generated seed can include dormant swatches. Colour sets describe the
    # visible paint, so check the native material switch before crediting one.
    for channel in index.channels:
        enabled=True
        for parent,options in channel['activeWhen'].items():
            chosen=row.get('colours',{}).get(parent)
            if isinstance(chosen,dict):
                chosen=chosen.get('optionId')
            if chosen is None:
                enabled=None
            elif chosen not in options:
                enabled=False
                break
        f['active:'+channel['path']]=enabled
    # An opaque upper layer can hide a paint channel even when the
    # underlying sampler is present. Use the preview's visibility metadata.
    for path,options in index.switches.items():
        selected=row.get('colours',{}).get(path)
        if isinstance(selected,dict):
            selected=selected.get('optionId')
        if selected not in options:
            for states in options.values():
                for channel,visible in states.items():
                    if visible=='隐藏' and f.get('active:'+channel) is not False:
                        f['active:'+channel]=None
            continue
        for channel,visible in options[selected].items():
            if visible=='隐藏':
                f['active:'+channel]=False
    for key,v in row.get('facts',{}).items():
        f[key]=v if f.get(key) in (None,v) else None
    if row.get('deepCatalogue') is True:
        f['deepCatalogue']=True
    return f


def _explicit(data,key):
    prefix=None
    if '=' in key:
        prefix=key.rsplit('=',1)[0]+'='
    if prefix:
        active=[k for k,v in data.items() if v is True and k.startswith(prefix)]
        if len(active)>1:
            return None
        if active and key not in data:
            return False
    return data.get(key)


def fact(data,key):
    if key.startswith('part:') and data.get('resolvedCatalogue') is True:
        return data.get(key)
    if '=' in key:
        # Legacy swatches store "path=id" while bound keys carry a colour: prefix.
        path=key.removeprefix('colour:').rsplit('=',1)[0]
        active=data.get('active:'+path,True)
        if active is not True:
            return active
    state=_explicit(data,key)
    if data.get('deepCatalogue') is True and key.startswith('part:') and '=' in key:
        # In a full descriptor path, slot names alternate with parent option IDs.
        # Only an observed, incompatible parent disproves a child. Missing evidence
        # for the required parent says nothing about whether the child is present.
        path=key[5:].rsplit('=',1)[0]
        while path.count('/')>=2:
            path,parent,_=path.rsplit('/',2)
            if _explicit(data,'part:'+path+'='+parent) is False:
                return None if state is True else False
    return state


def _paint_state(group,data):
    active=data.get('active:'+group['path'],True)
    if active is not True:
        return active
    keys=group['keys']
    prefix=keys[0].rsplit('=',1)[0]+'='
    observed=[k for k,v in data.items() if v is True and k.startswith(prefix)]
    if observed:
        return observed[0] in keys if len(observed)==1 else None
    return False if all(data.get(k) is False for k in keys) else None


def _hard(rule,data):
    for field in ('must','exclude','absentGroups'):
        for key in rule[field]:
            if not _RETIRED_JET(key):
                yield key,fact(data,key),field=='must'
    for group in rule.get('paint',()):
        if group['mode']!='prefer':
            yield group['path'],_paint_state(group,data),group['mode']=='must'


def preference_details(rule,data):
    result=[dict(id=p['id'],weight=p['weight'],met=fact(data,p['id']))
            for p in rule['prefer'] if not _RETIRED_JET(p['id'])]
    for group in rule.get('paint',()):
        if group['mode']=='prefer':
            result.append(dict(id=group['path'],weight=group.get('weight',1),
                               met=_paint_state(group,data),keys=group['keys'].copy()))
    return result


def match(rule,data):
    pending=False
    for _,state,expected in _hard(rule,data):
        if state is None:
            pending=True
        elif state is not expected:
            return False,None
    if pending:
        return None,None
    weights=preference_details(rule,data)
    total=sum(p['weight'] for p in weights)
    score=sum(p['weight'] for p in weights if p['met'] is True)
    return True,score/total if total else None


def ranked(hits):
    return sorted(hits,key=lambda h:-(h.get('score') or 0))
