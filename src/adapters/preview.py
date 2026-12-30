"""Bounded, in-memory caches for the pinned single-request helper.

Each worker validates the game installation before dispatch. None of these
objects is shared between builds, processes or application sessions.
"""
from collections import OrderedDict
from functools import lru_cache
from struct import Struct
from weakref import ref


def _bounded(load, identity, size, limit, entries):
    """Limit both retained buffer bytes and the number of Python objects."""
    items = OrderedDict()
    retained = 0

    def read(*args):
        nonlocal retained
        key = identity(*args)
        if key in items:
            items.move_to_end(key)
            return items[key][0]
        value = load(*args)
        if value is None:
            return None
        cost = size(value)
        if 0 < cost <= limit:
            while items and (len(items) >= entries or retained + cost > limit):
                _, (_, amount) = items.popitem(last=False)
                retained -= amount
            items[key] = value, cost
            retained += cost
        return value

    return read


def _cache_images(load, limit=128 << 20, entries=32):
    # The checked decoder always returns RGBA. The material compositor
    # tints into a new image and never pastes onto the source layer.
    return _bounded(load, lambda path: path, lambda im: im.size[0] * im.size[1] * 4,
                    limit, entries)


def _skin_key(path, pose):
    # A joint name is scoped to its geometry. Keep every matrix bit, even
    # when the same named joints have nearly identical transforms.
    return path, tuple((name, str(m.dtype), m.shape, m.tobytes())
                       for name, m in sorted(pose.items()))


def _skin_bytes(context):
    return context['slots'].nbytes + sum(
        a.nbytes for blend in context['blend'].values() for a in blend)


def _projected(np, exact):
    """Reuse projected triangle bounds for the emitters of one preview.

    The checked renderer allocates a new, immutable triangle array per flight.
    Keep all XY overlaps, including edge contacts, in their original order.
    The original visibility function still performs its full depth/ray test.
    """
    previous = bounds = None

    def exposed(points, faces):
        nonlocal previous, bounds
        if faces.nbytes > 24 << 20:
            return exact(points, faces)
        if previous is None or previous() is not faces:
            def axis(op, i):
                return op(op(faces[:, 0, i], faces[:, 1, i]), faces[:, 2, i])

            bounds = (axis(np.minimum, 0), axis(np.maximum, 0),
                      axis(np.minimum, 1), axis(np.maximum, 1))
            previous = ref(faces)
        x0, x1, y0, y1 = bounds
        lo, hi = points.min(0), points.max(0)
        keep = (x1 >= lo[0]) & (x0 <= hi[0]) & (y1 >= lo[1]) & (y0 <= hi[1])
        return exact(points, faces[keep])

    return exposed


def prepare_geometry(worker, limit=48 << 20):
    """Cache only immutable rig data. No colours, texture reads or jet estimates."""
    if getattr(worker, '_finder_geometry', False):
        return
    model = worker.appearance.model3d
    skin = worker.appearance.skin
    skin.prepare = _bounded(skin.prepare, _skin_key, _skin_bytes, limit, 32)

    # Parsed rest transforms are nine floats. Key by packed bytes to avoid
    # collapsing signed zero. Scene traversal multiplies into new arrays.
    transform = Struct('<9d')
    matrix = model._matrix

    @lru_cache(4096)
    def cached(raw):
        return matrix(transform.unpack(raw))

    model._matrix = lambda values: cached(transform.pack(*values))
    worker._finder_geometry = True


def prepare_model(worker):
    """Install lazy DDS caching only in a worker serving a preview request."""
    if getattr(worker, '_finder_model', False):
        return
    if hasattr(worker, 'appearance'):
        prepare_geometry(worker, limit=96 << 20)
    if hasattr(worker, 'emit'):
        worker.emit.exposed = _projected(worker.emit.np, worker.emit.exposed)
    worker.coating._read_image = _cache_images(worker.coating._read_image)
    worker._finder_model = True
