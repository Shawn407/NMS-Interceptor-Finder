"""Strict allow-list for portable designs. Game compatibility is checked separately."""
import math
import re


def blank():
    return dict(schemaVersion=3, name='未命名设计', galaxy=0, shipType='sentinel',
                design=dict(pose='flight', previewParts=[], colours={}),
                filter=dict(must=[], absentGroups=[], exclude=[], prefer=[], matchMode='constraints'),
                search=dict(mode='single', batchSize=10000, scope=dict(kind='randomCenter',radius=1),
                            stopOnMatch=False))


def require(ok, field):
    if not ok:
        raise ValueError(f'{field} 的值无效')


def label(value, field):
    require(isinstance(value,str) and 0 < len(value.strip()) <= 1024 and
            not re.search(r'[\x00-\x1f\\]|(?:^|[\s=])(?:/|[A-Za-z]:/)|(?:^|/)\.\.(?:/|$)', value), field)
    return value


def items(value, field):
    require(isinstance(value,list),field)
    return [label(x,f'{field}[{i}]') for i,x in enumerate(value)]


def mapping(obj, key, prefix=''):
    v=obj.get(key)
    require(isinstance(v,dict),prefix+key)
    return v


def scope_of(scope):
    field='search.scope.'
    k=scope.get('kind')
    require(k in ('manualCenter','randomCenter'),field+'kind')
    r=scope.get('radius')
    require(type(r) is int and 0 <= r <= 2**53-1,field+'radius')
    if k=='randomCenter':
        require(r==1,field+'radius')
        return dict(kind=k,radius=1)
    c=scope.get('center')
    require(isinstance(c,list) and len(c)==3,field+'center')
    for i,b in enumerate((2048,128,2048)):
        require(type(c[i]) is int and -b<=c[i]<b,field+f'center[{i}]')
    return dict(kind=k,center=c.copy(),radius=r)


def _paint(groups):
    require(isinstance(groups,list),'filter.paint')
    result=[]
    seen=set()
    for i,group in enumerate(groups):
        field=f'filter.paint[{i}]'
        require(isinstance(group,dict),field)
        path=label(group.get('path'),field+'.path')
        require(path not in seen,field+'.path')
        seen.add(path)
        mode=group.get('mode')
        require(mode in ('must','prefer','exclude'),field+'.mode')
        weight=group.get('weight',1)
        require(type(weight) in (int,float) and 0<weight<=2**53-1 and math.isfinite(weight),field+'.weight')
        keys=items(group.get('keys'),field+'.keys')
        require(keys and len(keys)==len(set(keys)),field+'.keys')
        # Structural keys carry the complete native material binding hash.
        prefixes={k.rpartition('=')[0] for k in keys if k.rpartition('=')[2]}
        require(len(prefixes)==1 and prefixes<={path,'colour:'+path}
                and all(k.rpartition('=')[2] for k in keys),field+'.keys')
        result.append(dict(path=path,keys=keys,mode=mode,weight=weight))
    return result


def normalize(doc, include_center=True):
    require(isinstance(doc,dict),'设计文件')
    version=doc.get('schemaVersion')
    require(type(version) is int and 1 <= version <= 3,'schemaVersion')
    out=blank()
    for key in ('galaxy','shipType'):
        require(type(doc.get(key)) is type(out[key]) and doc[key]==out[key],key)
    out['name']=label(doc.get('name'),'name')
    d=mapping(doc,'design')
    preview=out['design']
    require(d.get('pose') in ('flight','parked'),'design.pose')
    preview.update(pose=d['pose'],previewParts=items(d.get('previewParts',[]),'design.previewParts'))
    if 'gameBuild' in d:
        preview['gameBuild']=label(d['gameBuild'],'design.gameBuild')
    if 'selections' in d:
        key='design.selections'
        require(isinstance(d['selections'],list),key)
        selected={}
        for i,row in enumerate(d['selections']):
            p=f'{key}[{i}].'
            require(isinstance(row,dict),key)
            path=label(row.get('path'),p+'path')
            require(path not in selected,p+'path')
            selected[path]=dict(path=path,optionId=label(row.get('optionId'),p+'optionId'))
            if 'auto' in row:
                require(type(row['auto']) is bool,p+'auto')
                selected[path]['auto']=row['auto']
        preview['selections']=list(selected.values())
    colours=d.get('colours',{})
    require(isinstance(colours,dict),'design.colours')
    for path,choice in colours.items():
        label(path,'design.colours')
        k='design.colours.'+path
        if isinstance(choice,dict):
            value={a:label(choice.get(a),k+'.'+a) for a in ('palette','channel','optionId','material')}
            index=choice.get('index')
            require(type(index) is int and index>=0,k+'.index')
            value.update(index=index,regions=items(choice.get('regions'),k+'.regions'))
        else:
            value=label(choice,k)
        preview['colours'][path]=value
    f=mapping(doc,'filter')
    rules=out['filter']
    for a in ('must','exclude','absentGroups'):
        rules[a]=items(f.get(a,[]),'filter.'+a)
    if 'paint' in f:
        rules['paint']=_paint(f['paint'])
    require(f.get('matchMode') in ('constraints','exact'),'filter.matchMode')
    rules['matchMode']=f['matchMode']
    require(isinstance(f.get('prefer',[]),list),'filter.prefer')
    for i,row in enumerate(f.get('prefer',[])):
        k=f'filter.prefer[{i}]'
        require(isinstance(row,dict),k)
        w=row.get('weight')
        require(type(w) in (float,int) and 0<w<=2**53-1 and math.isfinite(w),k+'.weight')
        rules['prefer'].append(dict(id=label(row.get('id'),k+'.id'),weight=w))
    s=mapping(doc,'search')
    mode=s.get('mode')
    require(mode in ('batch','single','ten','continuous'),'search.mode')
    size=s.get('batchSize')
    require(type(size) is int and 0<size<=2**53-1,'search.batchSize')
    if 'stopRule' in s:
        require(s['stopRule'] in ('none','any','gold','rainbow'),'search.stopRule')
        out['search']['stopRule']=s['stopRule']
    stop=s.get('stopOnMatch',s['stopRule']=='any' if 'stopRule' in s else None)
    require(type(stop) is bool,'search.stopOnMatch')
    scope=scope_of(mapping(s,'scope','search.'))
    out['search'].update(mode='single' if mode=='batch' else mode,batchSize=size,stopOnMatch=stop)
    if include_center:
        out['search']['scope']=scope
    return out
