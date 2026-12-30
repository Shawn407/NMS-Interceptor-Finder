"""Stateless design editing. The offline vocabulary is intentionally partial."""
import random
from colorsys import rgb_to_hsv
from collections import Counter
from copy import deepcopy

if __package__.startswith('src.'):
    from ..core.catalogue import available, expand, invalid, editable
    from ..core.design import blank, normalize
    from ..core.guidance import BASE, OVERLAY, PRIMARY, SECONDARY, Guidance
    from ..core.match import EMPTY_GROUPS, NAMES, colour_key, conflicts, same_colour, unresolved
else:
    from core.catalogue import available, expand, invalid, editable
    from core.design import blank, normalize
    from core.guidance import BASE, OVERLAY, PRIMARY, SECONDARY, Guidance
    from core.match import EMPTY_GROUPS, NAMES, colour_key, conflicts, same_colour, unresolved


def slot(key,name,*choices):
    def option(item):
        value,desc,*children=item
        return dict(optionId=value,name=desc,empty='_NULL' in value,children=children)
    return dict(id=key,name=name,options=[option(x) for x in choices])


def offline():
    fin=slot('fin','翼鳍',('_TYPE_BLACK1Q','黑鳍'),('_TYPE_WHITE1Q','白鳍'))
    extra=slot('extra','加长翼',('_EXTRAWINGS_TOPS4Q','顶部延长',fin))
    upper=slot('upper','上翼',('_WINGSO_OFLIP','折叠翼',slot('var','翼型',('_VAR_1','一型',extra))),
               ('_WINGSO_NULL','无'))
    lower=slot('lower','下翼与腿',('_WINGSU_NULL','细腿'),('_WINGSU_LEGS','坦克腿'),
               ('_WINGSU_CBOT','下翼面',slot('jet','下喷口',('_JETBOT_A','A 型'))))
    nose=slot('nose','机鼻',('_AFRONT_SNOUT1','基础机鼻'),('_AFRONT_SNOUT2','加长机鼻',
              slot('grill','进气格栅',('_GRILL_SNOUT11','窄格栅'),('_GRILL_SNOUT22','宽格栅')),
              slot('jaw','前颚',('_TEETH_A','双牙'))))
    heavy=('_SKIRT_A','重装',
           slot('sideJet','侧引擎',('_SIDEENGINES_A2','双排')),
           slot('under','下挂翼',('_UNDERWING_A','翼片'),('_UNDERWING_NULL','无')),
           slot('sides','侧舷',('_ASIDES_A2','基础侧舷'),('_ASIDES_AE','加装侧舷')),nose,
           slot('armour','侧装甲',('_AALTSKIRT_A','装甲',slot('detail','装甲型',('_VAR_A7','七型'),('_VAR_A8','八型'))),('_AALTSKIRT_NULL','无')),
           slot('tips','翼端',('_AENDWINGS_ANT','触角'),('_AENDWINGS_NULL','无')),
           slot('flame','喷口组件',('_ENGINEFLAME_1','一型')),
           slot('trim','裙边',*[('_ASKIRTING_A1S'+i,'S'+i+' 型') for i in ('3','10','12')]))
    rows=expand(dict(roots=[
        slot('pit','驾驶舱',('_PIT_A','A 型'),('_PIT_B','B 型',
             slot('eye','灯带',('_LIGHTS_G1','G1 型'),('_LIGHTS_A1','A1 型'),('_LIGHTS_B1','B1 型'))),
             ('_PIT_C','C 型',slot('eye','眼型',('_LIGHTS_H','独眼'),('_LIGHTS_F','F 型'),('_LIGHTS_C','C 型')))),
        slot('flap','顶部小翼',('_TOPFLAP_NULL','无'),('_TOPFLAP_A','立翼')),
        slot('wing','机翼结构',('_WINGS_V','V 分支',upper,lower),
             ('_WINGS_H','H 分支',slot('blade','水平翼',('_WINGS1_NULL','无')))),
        slot('skirt','裙甲',heavy,('_SKIRT_B','轻装',slot('skirtWing','裙翼',('_SKIRTWINGS_NULL','无')))),
        slot('spine','背脊',('_ENGINE_NULL2','无'),('_ENGINE_A','引擎',slot('back','背部',('_BODYA_NULL','无')))),
        dict(id='SENTINELPROC.OVERLAY',name='机身覆盖层',kind='colour',
             options=[dict(optionId=str(i),name=f'覆盖层 {i}',materialOnly=True,regions=['机身']) for i in range(1,5)])
    ]))
    # This partial catalogue cannot prove a slot is mandatory just because
    # only one example of it is available. The fold joint is a known exception.
    for row in rows:
        row['fixed']=row['id']=='var'
    return rows


def _group(row):
    if row['kind']=='colour':
        return '机身配色与材质'
    key=(row.get('id') or row['path'].rsplit('/',1)[-1]).strip('_').lower()
    name=row['name']
    if key in ('pit','eye','lights','cockpit') or any(s in name for s in ('驾驶舱','眼型','灯带')):
        return '驾驶舱与眼型'
    if name in ('上翼架','下翼架'):
        return '机翼结构'
    if key in ('wingsu','lower','carriage','legs','landing') or '起落架' in name or '腿' in name:
        return '起落架与腿'
    if key in ('topflap','flap','engine','bodya','spine','back') or any(s in name for s in ('背脊','顶部小翼','背部')):
        return '背脊与顶部'
    if (key in ('skirt','sideengines','underwing','asides','afront','grill','teeth','aaltskirt',
                'aendwings','engineflame','askirting','skirtwings','altskirting','sidejet','under',
                'sides','nose','jaw','armour','detail','tips','flame','trim','skirtwing')
            or any(s in name for s in ('裙','侧装甲','机鼻','侧舷','前颚','格栅'))):
        return '侧裙与机鼻'
    return '机翼结构'


def _binding(path,option):
    if 'palette' not in option:
        return option['optionId']
    fields=('palette','channel','index','regions','optionId')
    return dict({k:option[k] for k in fields},material=option.get('material',path))


def _step(row):
    if row['kind']=='colour':
        return 4
    key=(row.get('id') or row['path'].rsplit('/',1)[-1]).strip('_').lower()
    if row['group']=='驾驶舱与眼型' or (not row['requires'] and key in ('wing','wings')):
        return 1
    # A wing's nozzles and fins follow the wing, even when a similarly named
    # slot under a skirt or spine belongs with the hull.
    root=row['path'].split('/',1)[0].strip('_').lower()
    if root in ('wing','wings'):
        return 2
    if root in ('skirt','spine','flap','topflap'):
        return 3
    return 2 if row['group'] in ('机翼结构','起落架与腿') else 3


def _stage(row):
    if row['kind']=='colour':
        return 6
    path=row['path'].split('/')
    slots=path[::2]
    if slots[0] in ('_PIT_','pit') or row['group']=='驾驶舱与眼型':
        return 1
    if any(k in slots for k in ('_ENGINE_','_TOPFLAP_','spine','flap')):
        return 5
    if slots[0] in ('_SKIRT_','skirt'):
        return 4
    # H mounts can split in either order. The last mount in the path
    # determines which surface the dependent lights and tips belong to.
    if '_WINGS1_BF' in path:
        return 2 if '_WINGS1B_' in slots or '_WINGS1C_' in slots else 3
    if '_WINGS1_TF' in path:
        return 3 if slots.count('_WINGS1H_')>1 or '_HORBOTW_' in slots else 2
    if any(k in slots for k in ('_WINGSU_','lower','_TRUNKBOT_','_NWBOT_')):
        return 3
    if '_NWTOP_' in slots or '_TRUNKTOP_' in slots:
        return 2
    return {'起落架与腿':3,'侧裙与机鼻':4,'背脊与顶部':5}.get(row['group'],2)


def _family(row,option):
    rgb=option.get('rgb')
    if not rgb:
        if row['path']=='SENTINELPROC.OVERLAY' and any(o.get('paintChannel') for o in row['options']):
            return '启用副漆' if option.get('paintChannel') else '不启用副漆'
        return row['name']
    hue,saturation,value=rgb_to_hsv(*(v/255 for v in rgb[:3]))
    if value<.18:
        return '黑色系'
    if saturation<.12:
        return '白色系' if value>.8 else '灰色系'
    return next(family+'色系' for limit,family in (
        (12,'红'),(40,'橙'),(67,'黄'),(165,'绿'),(194,'青'),(252,'蓝'),
        (292,'紫'),(345,'粉'),(361,'红')) if hue*360<limit)


# Existing designs can express a slot through a semantic constraint.
# A guided edit replaces that slot only, leaving independent rules intact.
_FEATURES={
    **EMPTY_GROUPS,'_SKIRT_A':('skirt.heavy',),
    **{'_TEETH_'+suffix:('jaw.twinFang',) for suffix in 'ABCD'},
    '_LIGHTS_H':('eye.single',),'_LIGHTS_H1':('eye.single',),'_WINGSU_LEGS':('landing.tank',),
    '_TOPFLAP_A':('body.topFlap',),'_ENGINE_A':('body.spine',),'_SKIRTWINGS_A':('wing.skirt',),
    '_WINGSU_OBOT':('wing.lowerSurface',),'_WINGSU_CBOT':('wing.lowerSurface',),
    **{'_WINGSO_'+suffix:('wing.upperSurface',) for suffix in ('OTOP','CTOP','OFLIP')},
    '_WINGSU_NULL':('wing.lowerSurface','slot.lowerV','landing.tank','landing.basic'),
    '_WINGS1_NULL':('wing.upperSurface','wing.lowerSurface','landing.basic'),
    '_EXTRAWINGS_TOPS4Q':('wing.longFlipWithFin',),'_EXTRAWINGS_TOPS4ZZ':('wing.longFlipWithFin',)
}


def _discard(rule,keys):
    for field in ('must','exclude','absentGroups'):
        rule[field]=[k for k in rule[field] if k not in keys]
    rule['prefer']=[p for p in rule['prefer'] if p['id'] not in keys]


# These eight mounts contain the lamps. Their actual wing surfaces live in
# the child TYPE slot, even though the parent is not an empty connector.
_LIGHT_MOUNTS={'_EXTRAWINGS_TOPS4Q','_EXTRAWINGS_TOPS4ZZ','_TRUNKTOP_B','_TRUNKBOT_B',
               '_EXTENSIONSBOT_A','_EXTENSIONSBOT_A1','_EXTENSIONSTOP_A','_EXTENSIONSTOP_A1'}


def _surface(row):
    parents=row['requires']
    return (row.get('id') in ('_TYPE_','fin') and bool(parents)
            and parents[max(parents,key=len)] in _LIGHT_MOUNTS)


def _required(row,paths):
    if row['kind']!='part':
        return False
    if row['step']==1 or row['fixed'] or _surface(row):
        return True
    # A structural parent may have no mesh of its own. Attach a variant
    # only when the child slot has no legal empty choice.
    if not row['requires'] or any(o.get('empty') for o in row['options']):
        return False
    parent=max(row['requires'],key=len)
    return any(o['optionId']==row['requires'][parent] and o.get('linked',False)
               for o in paths[parent]['options'])


def _default(row):
    ids=[o['optionId'] for o in row['options'] if not o.get('empty')]
    for preferred in ('_PIT_C','_LIGHTS_H','_WINGS_V'):
        if preferred in ids:
            return preferred
    return ids[0] if ids else row['options'][0]['optionId']


class Workshop:
    def __init__(self,presets=None,rows=None,build=None):
        self.rows=offline() if rows is None else [
            dict(r,name=r.get('name') or r.get('id') or r['path'],
                 options=[dict(o) for o in r['options']]) for r in rows]
        self.build=build
        self.presets=presets or []
        self.paths={r['path']:r for r in self.rows}
        self.ids={}
        self.keys=dict(NAMES)
        self.bindings={}
        self.colour_paths={}
        for r in self.rows:
            r['group']=_group(r)
            r['fixed']=(r['kind']=='part' and bool(r['requires']) and len(r['options'])==1
                        and not r['options'][0].get('empty') and r.get('fixed',True))
            r['step']=_step(r)
            r['stage']=_stage(r)
            r['emptyIds']=[o['optionId'] for o in r['options'] if o.get('empty')]
            if r['emptyIds']:
                self.keys['slot:'+r['path']]=r['name']
                self.keys['empty:'+r['path']]=r['name']+' · 留空'
            r['required']=_required(r,self.paths)
            for o in r['options']:
                oid=o['optionId']
                path=r['path']
                if r['kind']=='part':
                    self.ids.setdefault(oid,[]).append(path)
                    key='part:'+path+'='+oid
                else:
                    o['family']=_family(r,o)
                    binding=_binding(path,o)
                    key=colour_key(path,binding)
                    if key is None:
                        raise ValueError('材质绑定不完整 · '+path)
                    o['lockKey']=key
                    self.bindings[path,oid]=binding
                    self.colour_paths[key]=path
                self.keys[key]=r['name']+' · '+(o.get('name') or oid)
        self.guidance=Guidance(self.paths,self.keys,self.colour_paths)
        for option in self.paths.get(OVERLAY,{}).get('options',()):
            if self.guidance.overlay_effects:
                option['name'],option['effect']=self.guidance.overlay_effects[option['optionId']]
                self.keys[option['lockKey']]=self.paths[OVERLAY]['name']+' · '+option['name']
            else:
                option.pop('effect',None)
        self.fixed=sorted((r for r in self.rows if r['fixed']),key=lambda r:len(r['requires']))
        self.surfaces=[r for r in self.rows if _surface(r)]
        self.required=sorted((r for r in self.rows if r['required']),key=lambda r:len(r['requires']))

    def _assemble(self,sel,auto):
        for r in self.required:
            path=r['path']
            if path not in sel and all(sel.get(k)==v for k,v in r['requires'].items()):
                sel[path]=_default(r)
                auto.add(path)

    def _shape(self,doc,sel,auto):
        # Exact path rules also distinguish a bare lower slot from tank legs.
        # Use semantic absence only where the adapter can prove it.
        groups={
            '_WINGSO_NULL':['wing.upperSurface'],'_WINGSU_NULL':['wing.lowerSurface'],
            '_WINGS1_NULL':['wing.upperSurface','wing.lowerSurface'],
            '_TOPFLAP_NULL':['body.topFlap'],'_ENGINE_NULL2':['body.spine'],
            '_SKIRTWINGS_NULL':['wing.skirt'],'_EXTRAWINGS_NULLQ':['wing.longFlipWithFin'],
            '_EXTRAWINGS_NULLZZ':['wing.longFlipWithFin']
        }
        must=[]
        empty=set()
        for r in available(self.rows,sel):
            path=r['path']
            if r['kind']!='part' or path not in sel or r['fixed'] or (path in auto and r['step']!=1):
                continue
            oid=sel[path]
            missing=groups.get(oid)
            if missing:
                empty.update(missing)
            if not missing or oid=='_WINGSU_NULL':
                must.append('part:'+path+'='+oid)
        if {'wing.upperSurface','wing.lowerSurface'}<=empty:
            must.append('landing.basic')
        if not must and not empty:
            raise ValueError('请先装配部件，或选择不限条件')
        doc['filter'].update(must=must,absentGroups=sorted(empty),exclude=[],matchMode='constraints')

    def _skeleton(self):
        doc=blank()
        selected={}
        self._assemble(selected,set())
        doc['design']['selections']=[dict(path=p,optionId=v,auto=True) for p,v in selected.items()]
        return self(dict(action='check',doc=doc))['doc']

    def _attach_fixed(self,sel,auto,pending):
        for r in self.fixed:
            path=r['path']
            oid=r['options'][0]['optionId']
            if (path not in sel and oid not in pending and editable(r,sel)
                    and all(sel.get(k)==v for k,v in r['requires'].items())):
                sel[path]=oid
                auto.add(path)

    def _resolve_parts(self,d):
        """Resolve legacy IDs by the selected branch, without changing search rules."""
        items=d.get('selections',[])
        sel={x['path']:x['optionId'] for x in items}
        auto={x['path'] for x in items if x.get('auto')}
        pending=[]
        if self.build and 'gameBuild' not in d:
            pending=[(p,k) for p,k in sel.items() if p not in self.ids.get(k,())]
        # previewParts also contains the IDs of explicit selections. Never use a
        # duplicate from this list to repair a stale, build-specific path.
        represented=Counter(sel.values())
        for oid in d['previewParts']:
            if represented[oid]:
                represented[oid]-=1
            else:
                pending.append((None,oid))
        for path,value in d['colours'].items():
            sel[path]=value if isinstance(value,str) else value['optionId']
        # An imported list may put a child before its parent. Reconsider it only
        # after a parent was resolved. Ambiguous and unreachable IDs stay intact.
        while pending:
            incoming={oid for _,oid in pending}
            if d.get('gameBuild',self.build)==self.build:
                self._attach_fixed(sel,auto,incoming)
            unresolved_ids=[]
            for old,oid in pending:
                # A later parent can expose a second slot with the same ID.
                # Reserve all still possible slots before accepting the only one.
                choices=[p for p in self.ids.get(oid,()) if p not in sel and
                         all(sel[k]==v if k in sel else v in incoming
                             for k,v in self.paths[p]['requires'].items())]
                if len(choices)!=1 or not self.paths[choices[0]]['requires'].keys()<=sel.keys():
                    unresolved_ids.append((old,oid))
                    continue
                path=choices[0]
                if old is not None:
                    sel.pop(old)
                    if old in auto:
                        auto.remove(old)
                        auto.add(path)
                sel[path]=oid
            if len(unresolved_ids)==len(pending):
                break
            pending=unresolved_ids
        return sel,auto,[oid for old,oid in pending if old is None]

    def _attitude(self,rule,row,value,mode,before):
        if (row['kind']!='part' or mode not in ('must','prefer','any')
                or (value is None and mode!='any')):
            raise ValueError('请选择有效的部件、原生空位和态度')
        path=row['path']
        discard=set()
        removed_colours=set()
        for other in self.rows:
            p=other['path']
            if p!=path and (path not in other['requires'] or other['requires'][path]==value):
                continue
            if other['kind']=='colour':
                removed_colours.add(p)
                discard.update(o['lockKey'] for o in other['options'])
                continue
            discard.update(('slot:'+p,'empty:'+p))
            for o in other['options']:
                oid=o['optionId']
                discard.add('part:'+p+'='+oid)
                if p==path or p in before:
                    discard.update(_FEATURES.get(oid,()))
        _discard(rule,discard)
        if removed_colours and 'paint' in rule:
            rule['paint']=[g for g in rule['paint'] if g['path'] not in removed_colours]
        if mode=='any':
            return
        empty=value in row['emptyIds']
        key='part:'+path+'='+value
        if mode=='must':
            if empty:
                rule['absentGroups'].append('slot:'+path)
            else:
                rule['must'].append(key)
        elif mode=='prefer':
            rule['prefer'].append(dict(id='empty:'+path if empty else key,weight=1))

    def _attitudes(self,rule,sel):
        result={}
        prefer={p['id'] for p in rule['prefer']}
        for p,v in sel.items():
            row=self.paths.get(p)
            if row and row['kind']=='part':
                # Show existing semantic presets without converting their
                # portable filters into build-specific constraints.
                mode='any'
                if v in row['emptyIds']:
                    if set(EMPTY_GROUPS.get(v,())).intersection(rule['absentGroups']):
                        mode='must'
                else:
                    for feature in _FEATURES.get(v,()):
                        if feature in rule['must']:
                            mode='must'
                            break
                        if feature in prefer:
                            mode='prefer'
                result[p]=dict(mode=mode,value=v)
        for mode,keys in [('prefer',[p['id'] for p in rule['prefer']]),
                          ('must',rule['must']+rule['absentGroups'])]:
            for key in keys:
                if key.startswith('part:') and key in self.keys:
                    path,value=key[5:].rsplit('=',1)
                elif (key in self.keys and (key.startswith('empty:') or
                      (key.startswith('slot:') and key in rule['absentGroups']))):
                    path=key.split(':',1)[1]
                    empty=self.paths[path]['emptyIds']
                    value=sel[path] if sel.get(path) in empty else empty[0]
                else:
                    continue
                result[path]=dict(mode=mode,value=value)
        return result

    def _paint(self,rule,payload):
        path=payload.get('path')
        mode=payload.get('mode')
        row=self.paths.get(path) if isinstance(path,str) else None
        if not row or row['kind']!='colour' or mode not in ('must','prefer','exclude','any'):
            raise ValueError('涂装通道或态度无效')
        values=payload.get('values',[])
        options={o['optionId']:o['lockKey'] for o in row['options']}
        if (not isinstance(values,list) or not all(isinstance(v,str) and v in options for v in values)
                or len(set(values))!=len(values) or (mode!='any' and not values)):
            raise ValueError('请为该通道选择有效且不重复的颜色')
        _discard(rule,set(options.values()))
        paint=[g for g in rule.get('paint',()) if g['path']!=path]
        if mode!='any':
            paint.append(dict(path=path,keys=[options[v] for v in values],mode=mode,weight=1))
        if paint:
            rule['paint']=paint
        else:
            rule.pop('paint',None)

    def _preview_paint(self,path,values,sel,updated):
        # Only the clicked channel changes. An inactive secondary colour can
        # be prepared now and is sampled only when its overlay is enabled.
        row=self.paths[path]
        if row not in available(self.rows,sel):
            raise ValueError('无法选择该分支')
        if not values:
            if row['required']:
                raise ValueError('该通道必须保留一个选项')
            sel.pop(path,None)
            return
        if path==PRIMARY and BASE not in sel and row.get('activeWhen')=={BASE:['1']} and (BASE,'1') in self.bindings:
            sel[BASE]='1'
            updated.add(BASE)
        if not editable(row,sel) and path!=SECONDARY:
            raise ValueError('请先选择启用该色板的材质')
        sel[path]=values[-1]
        updated.add(path)

    def _paint_errors(self,rule):
        errors=[]
        if not rule.get('paint'):
            return errors
        allowed={r['path']:{o['lockKey'] for o in r['options']} for r in self.rows if r['kind']=='colour'}
        for key in rule['must']:
            if key in self.colour_paths:
                allowed[self.colour_paths[key]].intersection_update([key])
        for key in rule['exclude']:
            if key in self.colour_paths:
                allowed[self.colour_paths[key]].discard(key)
        for group in rule.get('paint',()):
            path=group['path']
            keys=set(group['keys'])
            if any(self.colour_paths.get(k)!=path for k in keys):
                errors.append('涂装条件与当前通道不符 · '+path)
                continue
            if group['mode']=='must':
                allowed[path].intersection_update(keys)
            elif group['mode']=='exclude':
                allowed[path].difference_update(keys)
        for group in rule.get('paint',()):
            path=group['path']
            if group['mode']=='prefer' or path not in allowed:
                continue
            row=self.paths[path]
            can_disable=False
            for switch,choices in row.get('activeWhen',{}).items():
                if switch not in allowed:
                    errors.append(row['name']+'缺少启用该色板的材质')
                    continue
                eligible={o['lockKey'] for o in self.paths[switch]['options'] if o['optionId'] in choices}
                if allowed[switch]-eligible:
                    can_disable=True
                if group['mode']=='must' and not eligible.intersection(allowed[switch]):
                    errors.append(row['name']+'与已锁定的材质不兼容')
            if not allowed[path] and not (group['mode']=='exclude' and can_disable):
                errors.append(row['name']+'没有可用的涂装选项')
        return errors

    def __call__(self,payload):
        action=payload['action']
        if action=='init':
            return dict(presets=self.presets,rows=self.rows,features=self.keys,blank=blank(),
                        skeleton=self._skeleton(),build=self.build)
        if action=='export':
            return normalize(payload['doc'],include_center=payload.get('center') is True)
        doc=normalize(payload['doc'])
        d=doc['design']
        sel,auto,unknown=self._resolve_parts(d)
        same_build=d.get('gameBuild',self.build)==self.build
        assembly=payload.get('assembly') is True and action in ('choose','attitude','random','fill')
        if same_build:
            self._attach_fixed(sel,auto,unknown)
            if assembly:
                self._assemble(sel,auto)
        original=d['colours']
        updated=set()
        removed=[]
        if action in ('choose','attitude'):
            path=payload['path']
            value=payload['optionId'] if 'optionId' in payload else payload['value']
            row=self.paths.get(path)
            if row not in available(self.rows,sel) or (value is not None and
                    value not in [o['optionId'] for o in row['options']]):
                raise ValueError('无法选择该分支')
            if (assembly or action=='attitude') and value is None and row['required']:
                raise ValueError(row['name']+'是必选件，请直接更换款式')
            if value is not None and not editable(row,sel):
                raise ValueError('请先选择启用该色板的材质')
            if action=='attitude':
                self._attitude(doc['filter'],row,value,payload.get('mode'),sel)
            if value is None and row['fixed']:
                # Clearing an explicit choice restores its automatic connection.
                value=row['options'][0]['optionId']
                sel[path]=value
                auto.add(path)
            elif value is None:
                sel.pop(path,None)
                auto.discard(path)
            else:
                sel[path]=value
                updated.add(path)
                auto.discard(path)
            for r in self.rows:
                p=r['path']
                if p in sel and path in r['requires'] and r['requires'][path]!=value:
                    previous=sel.pop(p)
                    auto.discard(p)
                    label=next((o['name'] for o in r['options'] if o['optionId']==previous and o.get('name')),previous)
                    removed.append(r.get('name',p)+' · '+label)
            if same_build:
                self._attach_fixed(sel,auto,unknown)
        elif action=='relax':
            doc['filter']=self.guidance.relax(doc['filter'])
        elif action=='excludeOrange':
            doc['filter']=self.guidance.exclude_orange(doc['filter'])
        elif action=='paint':
            self._paint(doc['filter'],payload)
            if payload.get('preview') is True:
                self._preview_paint(payload['path'],payload.get('values',[]),sel,updated)
        elif action in ('random','fill'):
            fixed=set(payload.get('fixed',[]))
            for p in list(fixed):
                if p in self.paths:
                    fixed.update(self.paths[p]['requires'])
            for r in self.rows:
                p=r['path']
                if r['kind']=='colour' and (action=='fill' or not editable(r,sel)):
                    continue
                if not all(sel.get(k)==v for k,v in r['requires'].items()):
                    if p in sel:
                        removed.append(r.get('name',p)+' · '+sel.pop(p))
                elif r['fixed']:
                    if p not in sel:
                        sel[p]=r['options'][0]['optionId']
                        auto.add(p)
                elif p not in sel or (action=='random' and p not in fixed):
                    sel[p]=random.choice(r['options'])['optionId']
                    updated.add(p)
                    if action=='fill':
                        auto.add(p)
                    else:
                        auto.discard(p)
        elif action not in ('check','exact','shape'):
            raise ValueError('未知的工坊操作')
        if assembly and same_build:
            self._assemble(sel,auto)
        if same_build:
            for row in self.surfaces:
                path=row['path']
                if path not in sel and all(sel.get(k)==v for k,v in row['requires'].items()):
                    sel[path]=_default(row)
                    auto.add(path)
        bad=unknown+invalid(self.rows,sel)
        if d.get('gameBuild') and d['gameBuild']!=self.build:
            bad.append('构建不同，需重新核验')
        if self.build:
            d.setdefault('gameBuild',self.build)
        d['selections']=[]
        d['colours']={}
        for path,value in sel.items():
            row=self.paths.get(path,{})
            if row.get('kind')=='colour' or path in original:
                binding=self.bindings.get((path,value),value)
                if path in original and path not in updated:
                    if not same_colour(original[path],binding) and path not in bad:
                        bad.append(path)
                    binding=original[path]
                d['colours'][path]=deepcopy(binding)
            else:
                d['selections'].append(dict(path=path,optionId=value,auto=path in auto))
        d['previewParts']=unknown+[x['optionId'] for x in d['selections']]
        if action=='exact':
            locks=[]
            skipped=bad.copy()
            for row in available(self.rows,sel):
                path=row['path']
                if path in auto or path not in sel or path in bad:
                    skipped.append(row.get('name',path))
                    continue
                if row['kind']=='part':
                    locks.append('part:'+path+'='+sel[path])
                else:
                    locks.append(colour_key(path,d['colours'][path]))
            return dict(locks=locks,skipped=skipped)
        if action=='shape':
            if bad:
                raise ValueError('请先处理失效部件或构建差异')
            self._shape(doc,sel,auto)
        f=doc['filter']
        locks=set(f['must'])
        for k in f['must']:
            if k in self.colour_paths:
                row=self.paths[self.colour_paths[k]]
                locks.update('part:'+p+'='+v for p,v in row['requires'].items())
                continue
            if not k.startswith('part:') or k not in self.keys:
                continue
            path,oid=k[5:].rsplit('=',1)
            locks.update('part:'+parent+'='+option for parent,option in self.paths[path]['requires'].items())
            if oid=='_WINGSU_LEGS':
                locks.add('landing.tank')
            if oid=='_WINGSU_CBOT':
                locks.add('wing.lowerSurface')
            if oid=='_WINGSO_OFLIP':
                locks.add('wing.upperSurface')
        for key in tuple(locks):
            if key.startswith('part:') and key in self.keys:
                p,v=key[5:].rsplit('=',1)
                if v not in self.paths[p]['emptyIds']:
                    locks.add('slot:'+p)
        errors=conflicts(dict(f,must=sorted(locks)))+['尚未识别的条件 · '+k for k in unresolved(f,self.keys)]
        errors.extend(self._paint_errors(f))
        guidance=self.guidance.assess(f,errors)
        if not errors and guidance['conflicts'] and self.guidance.branches.native:
            errors.extend(guidance['conflicts'])
        inactive=[r['path'] for r in self.rows if not editable(r,sel)]
        return dict(doc=doc,selected=sel,invalid=bad,removed=removed,errors=errors,inactive=inactive,
                    attitudes=self._attitudes(f,sel),guidance=guidance)
