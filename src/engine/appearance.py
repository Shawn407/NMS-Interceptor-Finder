"""Private Sentinel component inspection. Parsed assets live only in RAM."""
import numpy as np
from shapes import generator, textures, model3d, anim, skin

SHIP = "sentinel"


def _model(seed, flying, parts=None, fill=False):
    here = {}
    model3d.ship_meshes(seed, SHIP, parts, fill, collect=here)
    pose = anim.ship_pose(SHIP, flying, here)
    joints = anim.driven(SHIP, here)
    if flying and not pose:
        raise ValueError("flight animation unavailable")
    raw = model3d.ship_meshes(seed, SHIP, parts, fill, pose, joints)
    return raw, pose


def _instances(raw, pose, only_jets=False):
    bend = {}
    drawn = set()
    for g,h,world,cls,posed,first,material,owner,branch in raw:
        kind, shader = model3d._material_class(material)
        if only_jets and (kind != model3d.MAT_JET or not any(n.upper()=="STAGE1" for n in branch)):
            continue
        if not g:
            raise ValueError("missing mesh geometry")
        if g not in bend:
            bend[g] = skin.prepare(g,pose) if pose else None
        ctx = bend[g]
        frame = world if ctx is not None else posed
        key = g,h,tuple(frame.round(4).ravel())
        if key in drawn:
            continue
        drawn.add(key)
        p,n,uv,idx = model3d._meshset(g)[h]
        if not len(p) or not len(idx) or len(idx)%3 or int(idx.max())>=len(p):
            raise ValueError("invalid geometry")
        p = p.astype(np.float32)
        if ctx is not None:
            p = skin.deform(ctx,h,p,first)
            if not only_jets:
                n = skin.deform_normals(ctx,h,n,first)
        v = (p @ frame[:3,:3].T + frame[:3,3]).astype(np.float32)
        if not np.isfinite(v).all():
            raise ValueError("invalid vertex")
        if not only_jets:
            n = model3d._turn_normals(n,frame)
            if np.linalg.det(frame[:3,:3])<0:
                idx = idx.reshape(-1,3)[:,[0,2,1]].reshape(-1)
        yield dict(positions=v, normals=n, uv=uv, indices=idx, owner=owner, path=branch,
                   material=material, group=cls, kind=kind, shader=shader, geometry=g, hash=h)


def meshes(seed:int, flying=True, parts=None, fill=False):
    """Unmerged native surface records, each with its own material and owning part."""
    raw,pose = _model(seed,flying,parts,fill)
    return list(_instances(raw,pose))


def components(positions,indices):
    p, ids = np.unique(positions.round(5), axis=0, return_inverse=True)
    edges=ids.ravel()[indices].reshape(-1,3)
    roots=list(range(len(p)))
    def root(i):
        while roots[i]!=i:
            roots[i]=roots[roots[i]]
            i=roots[i]
        return i
    for a,b,c in edges:
        roots[root(b)]=root(a)
        roots[root(c)]=root(a)
    groups={}
    for i in np.unique(edges):
        groups.setdefault(root(i),[]).append(i)
    return [p[part] for part in groups.values()]


def _emitter_id(component):
    # Stage1 and Stage2 are alternate render effects of one nozzle. Stage1
    # contains one connected surface per nozzle, sometimes several per mesh.
    # Bounds and world positions distinguish repeated and mirrored nozzles.
    bounds = np.stack([component.min(0), component.max(0)])
    coords = np.rint(bounds.ravel()*10000).astype(int)
    return "jet-" + "_".join(map(str,coords))


def inspect_flight(seed:int):
    raw,pose = _model(seed,True)
    selected = [r for r in raw if model3d._material_class(r[6])[0]==model3d.MAT_JET]
    emitters = {}
    stages = []
    for m in _instances(raw,pose,only_jets=True):
        ids = [_emitter_id(c) for c in components(m["positions"],m["indices"])]
        emitters.update(dict.fromkeys(ids))
        stages.append(dict(part=m["owner"],name=m["path"][-1],meshHash=m["hash"],
                           material=m["material"].replace("\\","/").split("/")[-1],
                           materialClass=m["kind"],instances=ids))
    if not emitters:
        raise ValueError("no Stage1 nozzle geometry")
    return dict(rawMeshes=len(raw),jetMeshes=len(selected),flightPoseJoints=len(pose),
                stages=stages,flightEmitters=list(emitters))


def look(seed:int):
    if type(seed) is not int or not 0<=seed<1<<64:
        raise ValueError("expected an unsigned 64-bit seed")
    parts = generator.part_ids(seed,SHIP)
    textures_used = textures.ship_look(seed,SHIP)["textures"]
    colours = {x["list"]+"."+x["layer"]:x["option"] for x in textures_used}
    if "SENTINELPROC.OVERLAY" not in colours:
        raise ValueError("no Sentinel overlay")
    return dict(parts=parts,colours=colours,flightEmitters=inspect_flight(seed)["flightEmitters"])
