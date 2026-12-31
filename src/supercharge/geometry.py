"""Technology slots use one-based (row, column), starting at the top left."""
from math import isfinite

SHAPES=('square','T','L','Z','I','trio')


def _slots(cells, size):
    points=set()
    for cell in cells:
        if not isinstance(cell,(list,tuple)) or len(cell)!=2:
            raise ValueError('增压槽坐标格式错误')
        row,col=cell
        if type(row) is not int or type(col) is not int or not (1<=row<=3 and 1<=col<=10):
            raise ValueError('增压槽超出科技栏范围')
        if (row,col) in points:
            raise ValueError('增压槽重复')
        points.add((row,col))
    if len(points)!=size:
        raise ValueError('增压槽数量与等级不符')
    return points


def classify(cells):
    points=_slots(cells,4)
    neighbours={(r,c):points & {(r-1,c),(r+1,c),(r,c-1),(r,c+1)} for r,c in points}
    left=points.copy()
    while left:
        component=set()
        todo={left.pop()}
        while todo:
            p=todo.pop()
            component.add(p)
            todo.update(neighbours[p]-component)
        left-=component
        if len(component)==3:
            return 'trio'
        if len(component)==4:
            degrees=sorted(map(len,neighbours.values()))
            if degrees==[2]*4:
                return 'square'
            if degrees==[1,1,1,3]:
                return 'T'
            # The remaining paths are horizontal (4 rows don't fit),
            # bent once (L/J), or bent twice (Z/S).
            if degrees==[1,1,2,2]:
                rows,cols=zip(*points)
                if len(set(rows))==1:
                    return 'I'
                if any(axis.count(value)==3 for axis in (rows,cols) for value in axis):
                    return 'L'
                return 'Z'
    return None


def result(row):
    lat,lon,rank=row['lat'],row['lon'],row['rank']
    if not all(type(v) in (int,float) and isfinite(v) and abs(v)<=bound
               for v,bound in ((lat,90),(lon,180))) or rank not in ('C','B','A','S'):
        raise ValueError('坠船候选坐标或等级异常')
    initial=_slots(row['initial'],'CBAS'.index(rank)+1)
    kind=classify(row['final'])
    final=set(map(tuple,row['final']))
    if not initial<=final:
        raise ValueError('升级未保留初始增压槽')
    if kind:
        return dict(lat=lat,lon=lon,rank=rank,type=kind,
                    initial=sorted(row['initial']),final=sorted(row['final']),
                    added=[list(p) for p in sorted(final-initial)])
