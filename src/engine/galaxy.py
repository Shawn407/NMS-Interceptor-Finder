"""Private, deterministic offline generator. No game state or expected data inputs."""
from threading import Lock

_lock = Lock()
_instance = None


def pack(key: tuple) -> int:
    """Euclid, no planet. Universal address layout in Shipwright's locate.py (systems/LICENSE)."""
    if type(key) is not tuple or len(key) != 4 or any(type(i) is not int for i in key):
        raise ValueError("Expected (x,y,z,system)")
    x, y, z, system = key
    if not (-2048 <= x <= 2047 and -128 <= y <= 127 and -2048 <= z <= 2047 and 0 <= system <= 4095):
        raise ValueError("System coordinate outside the portal address range")
    return (x & 0xFFF) | (z & 0xFFF) << 12 | (y & 0xFF) << 24 | system << 40


def generate(key: tuple, planets: bool) -> dict:
    """hasInterceptor only signals an eligible seed. Full confirmation requires planets."""
    global _instance
    ua = pack(key)
    if type(planets) is not bool:
        raise ValueError("Expected a boolean for planets")
    with _lock:
        if _instance is None:
            from systems.systemgen import SystemGen
            _instance = SystemGen()
        try:
            return _instance.system(ua, planets)
        except Exception:
            _instance = None
            raise
