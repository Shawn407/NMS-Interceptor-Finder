"""Living Ship previews. Game meshes, animations and textures stay in worker memory."""
from functools import lru_cache
import re


def _seed(value):
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(r'(?:0[xX])?[a-fA-F0-9]{16}', value):
        return int(value, 16)
    if type(value) is int and 0 <= value < 1 << 64:
        return value
    raise ValueError('生物飞船种子格式有误')


def _distinct(meshes, equal):
    """The model exporter leaves identical *Shape copies on some crests and feet."""
    originals = {}
    for mesh in meshes:
        name = mesh['path'][-1]
        if not name.endswith('Shape'):
            originals[mesh['owner'],mesh['material'],name] = mesh
    for mesh in meshes:
        name = mesh['path'][-1]
        if name.endswith('Shape'):
            src = originals.get((mesh['owner'],mesh['material'],name[:-5]))
            if src and all(equal(src[k],mesh[k]) for k in ('positions','indices','normals','uv')):
                continue
        yield mesh


def _meshes(selections, flying):
    import numpy as np
    import appearance, native
    from shapes import anim
    # Gameplay stores canonical option IDs without LOD suffixes. Reinsert
    # the single cockpit holder hidden by the public part catalogue.
    pairs = [(s['path'],s['optionId']) for s in selections]
    pairs.append(('_COCKPITS_', '_COCKPITS_1'))
    scene = {}
    native._walk_selected(pairs, 'living', collect=scene)
    pose = anim.ship_pose('living', flying, scene)
    if flying and not pose:
        raise ValueError('缺少生物飞船原生飞行姿态')
    raw = native._walk_selected(pairs, 'living', pose=pose, joints=anim.driven('living',scene))
    return _distinct(list(appearance._instances(raw,pose)),np.array_equal)


@lru_cache(64)
def _layers(material):
    from shapes import textures as tx
    lists = tx.material_lists(material)
    return tx.merge([tx.texture_list(p) for p,n in lists.items() for _ in range(n)])


def _chosen(options, name):
    # Only custom blueprints lack a seed. Select the first applicable
    # layer in native catalogue order, with no synthetic random seed.
    return next((o for o in options if o['weight'] > 0 and (name is None or o['name']==name)), None)


def _recipe(material, colours, seed, table, body):
    """Use each sampler's own layer list, including pulse and engine maps."""
    import bioparts
    import numpy as np
    from shapes import textures as tx, gamefiles
    layers = _layers(material)
    if seed is None or any(layer['name']=='BASEU' for layer,_,_ in layers):
        picked = []
        for layer,_,options in layers:
            if layer['prob'] <= 0:
                continue
            if seed is not None and layer['name'] not in body:
                continue
            picked.append((layer,_chosen([o for o,_ in options],body.get(layer['name']))))
    else:
        picked = tx.pick(layers,seed,table)
    recipe, channels = [], []
    for _, opt in reversed(picked):
        if opt is None:
            continue
        tint = None
        palette,alt = opt['palette'],opt['alt']
        name = tx.PALETTE_NAMES[palette]
        if name in colours and alt==0:
            tint = bioparts.rgb(name,colours[name])
            if name not in channels:
                channels.append(name)
        elif table is not None:
            # Non-editable, seed-dependent details such as shimmer and gun trims.
            base = tx.colour(table,palette,alt)
            if base is not None:
                tint = tuple(int(v) for v in np.rint(np.clip(base[:3],0,1)*255))
        recipe.append((gamefiles.norm(opt['texture']),tint))
    return tuple(recipe),channels


def packet(selections, colours, flying, seed=None):
    import numpy as np
    import bioparts, coating, native
    from shapes import gamefiles, model3d, textures as tx
    if type(flying) is not bool:
        raise ValueError('无效的生物飞船姿态')
    seed = _seed(seed)
    selections,colours = bioparts.validate(selections,colours)
    paths = {s['optionId']:s['path'] for s in selections}
    tables = tx.palette_table(seed) if seed is not None else None
    body = bioparts.texture_choices(seed) if seed is not None else {}
    samples, images, batches = {}, {}, []
    for mesh in _meshes(selections,flying):
        kind = mesh['kind']
        if kind is None or kind in model3d.MAT_SKIP or mesh['group']=='skip':
            continue
        # BioShip Stage1 is a luminous nozzle cap. The exhaust is Stage2.
        if not flying and (kind == model3d.MAT_JET or 'Stage2' in mesh['path']):
            continue
        material = gamefiles.norm(mesh['material'])
        if material not in samples:
            sampler = coating._sampler(material)
            uniform = native._uniforms(material)
            image, opacity, channels = None, None, []
            if sampler:
                recipe,channels = _recipe(material,colours,seed,tables,body)
                first = recipe[0][0] if recipe else sampler[0]
                key = first,recipe
                if key not in images:
                    surface = coating._surface(first,recipe)
                    if surface is None:
                        raise ValueError('生物飞船纹理不可用')
                    images[key] = np.asarray(surface)
                image = images[key]
                # The cockpit film, membranes and exhaust carry their own
                # opacity in DDS alpha. On layered body maps alpha only masks
                # individual layers and is already baked into the diffuse RGB.
                name = material.rsplit('/',1)[-1]
                if name in ('bioshipflashmat.material.mbin','membrane_mat.material.mbin') or (
                        kind in model3d.MAT_GLOW and 'engine' in name):
                    rgba = np.asarray(coating._read_image(first))
                    opacity = rgba[:,:,3:4]
            samples[material] = image,opacity,channels,uniform
        image,opacity,channels,uniform = samples[material]
        colour = np.asarray(uniform['gMaterialColourVec4'][:3],np.float32)
        rgb = (native._sample(image,mesh['uv'])*colour if image is not None
               else np.broadcast_to(colour*255,mesh['positions'].shape))
        glow = kind in model3d.MAT_GLOW
        lit = native._shade(mesh,rgb,uniform,glow)
        owner = paths[mesh['owner']] if mesh['owner'] else ''
        batches.append(dict(path=owner,material=material.rsplit('/',1)[-1].upper(),
                            glow=glow,channels=channels,
                            positions=native._encode(mesh['positions'],'<f4'),
                            indices=native._encode(mesh['indices'],'<u4'),
                            colors=native._encode(lit,'u1')))
        if opacity is not None:
            alpha = native._sample(opacity,mesh['uv'])[:,0]
            batches[-1]['alpha'] = native._encode(np.rint(alpha).clip(0,255),'u1')
    # The software rasterizer composites these over the opaque hull.
    batches.sort(key=lambda batch: 'alpha' in batch)
    if not batches:
        raise ValueError('生物飞船没有可显示的网格')
    return dict(batches=batches,flightEmitters=[],centers=[])
