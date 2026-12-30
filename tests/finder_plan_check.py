"""Check the built-in presets against their offline fixtures.

This is a deliberately small test oracle for the known branches. The product
must derive its full catalogue from the installed game, not this vocabulary.
"""

import json
import math
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def load(path):
    return json.loads(path.read_bytes())


def _state(present, absent):
    """Only explicit, uncontradicted evidence settles a hard condition."""
    return present if present != absent else None


def features(row, change):
    dropped = change.get("dropPartsFromSample", {}).get(row["id"], [])
    parts = set(row["parts"]).difference(dropped)
    overlay = None if row["id"] in change.get("dropOverlayFromSamples", ()) else row.get("overlay")
    h_empty = {"_WINGS_H", "_WINGS1_NULL"} <= parts
    v_empty = {"_WINGSO_NULL", "_WINGSU_NULL", "_WINGS_V"} <= parts
    tank = "_WINGSU_LEGS" in parts
    lower_wing = "_WINGSU_CBOT" in parts
    long = {"_WINGSO_OFLIP", "_EXTRAWINGS_TOPS4Q"} <= parts
    blank_upper = h_empty or "_WINGSO_NULL" in parts
    blank_lower = h_empty or tank or "_WINGSU_NULL" in parts
    lights = {part for part in parts if part.startswith("_LIGHTS_")}
    jets = row.get("jetCount")
    # Only this small reference set uses the overlay as a colour proxy.
    black = None if overlay is None else overlay == "3"
    return {
        "landing.tank": _state(tank, h_empty or lower_wing or "_WINGSU_NULL" in parts),
        "landing.basic": _state(h_empty or v_empty, tank or lower_wing),
        "wing.longFlipWithFin": _state(long, blank_upper),
        "wing.upperSurface": _state("_WINGSO_OFLIP" in parts, blank_upper),
        "wing.lowerSurface": _state(lower_wing, blank_lower),
        "wing.skirt": False if "_SKIRTWINGS_NULL" in parts else None,
        "body.topFlap": _state("_TOPFLAP_A" in parts, "_TOPFLAP_NULL" in parts),
        "body.spine": _state("_ENGINE_A" in parts, "_ENGINE_NULL2" in parts),
        "skirt.heavy": _state("_SKIRT_A" in parts, "_SKIRT_B" in parts),
        "eye.single": _state({"_PIT_C", "_LIGHTS_H"} <= parts, bool(lights - {"_LIGHTS_H"})),
        "jaw.twinFang": True if "_TEETH_A" in parts else None,
        "hull.black": black,
        "SENTINELPROC.OVERLAY=3": black,
        **{f"jets.{n}": None if jets is None else jets == n for n in (1, 3, 11)},
    }


def evaluate(design, rows, change=None):
    change = change or {}
    rules = design["filter"]
    must = set(rules["must"]).union(change.get("addMust", []))
    avoid = set(rules["exclude"]).union(change.get("addExclude", []))
    empty = set(rules["absentGroups"]).union(change.get("addAbsentGroups", []))
    empty.difference_update(change.get("removeAbsentGroups", []))
    invalid = (must & (avoid | empty) or
               ("landing.tank" in must and "slot.lowerV" in empty) or
               ("wing.longFlipWithFin" in must and "wing.upperSurface" in empty))
    if invalid:
        return None
    matches, pending, scores = [], [], {}
    for row in rows:
        key = row["id"]
        f = features(row, change)
        if any(f[x] is False for x in must) or any(f[x] is True for x in avoid | empty):
            continue
        if any(f[x] is None for x in must | avoid | empty):
            pending.append(key)
            continue
        matches.append(key)
        prefs = rules["prefer"]
        if prefs:
            total = sum(item["weight"] for item in prefs)
            scores[key] = sum(item["weight"] for item in prefs if f[item["id"]]) / total
    return matches, pending, scores


def system(code, galaxy):
    assert re.fullmatch("[0-9A-F]{12}", code)
    return (int(code[1:4], 16) << 40) | (galaxy << 32) | int(code[4:], 16)


def shared_checks(designs, rows):
    spec = load(FIXTURES / "shared-scan.json")
    for case in spec["scenarios"]:
        reads, checks, totals = 0, 0, {}
        for window in case["windows"]:
            ongoing = set(window)
            totals.update(dict.fromkeys(window, 0))
            for key in spec["order"]:
                if not ongoing:
                    break
                reads += 1
                row = rows[key]
                for name in window:
                    if name not in ongoing:
                        continue
                    checks += 1
                    if evaluate(designs[name], [row])[0]:
                        totals[name] += 1
                        if name in case.get("firstHitStop", []):
                            ongoing.remove(name)
        result = dict(baseReads=reads, checks=checks, matchCounts=list(totals.values()))
        assert result == case["expected"], (case["id"], result)
    return len(spec["scenarios"])


def check():
    tests = load(FIXTURES / "expectations.json")
    data = load(FIXTURES / tests["source"])
    rows = {row["id"]: row for row in data["samples"]}
    assert len(rows) == len(data["samples"]) == 8
    designs = {f.stem: load(f) for f in (ROOT / "examples").glob("*.json")}
    assert {d["search"]["mode"] for d in designs.values()} == {"single", "ten", "continuous"}
    assert {case["design"] for case in tests["presetCases"]} == designs.keys()
    for design in designs.values():
        assert design["schemaVersion"] == 3 and design["shipType"] == "sentinel"
        search = design["search"]
        assert design["galaxy"] == 0 and search["batchSize"] == 10_000
        assert search["scope"] == {"kind": "randomCenter", "radius": 1}
        assert type(search["stopOnMatch"]) is bool
        assert design["filter"]["matchMode"] == "constraints"
        assert all(item["weight"] > 0 for item in design["filter"]["prefer"])
        assert design["design"]["previewParts"] and isinstance(design["design"]["colours"], dict)
    for case in tests["presetCases"]:
        result = evaluate(designs[case["design"]], rows.values(), case.get("change"))
        if case.get("expectedState") == "invalid_design":
            assert result is None and case["jobsCreated"] == 0, case["caseId"]
            continue
        assert result is not None, case["caseId"]
        matches, pending, scores = result
        assert matches == case["expectedMatches"], (case["caseId"], matches)
        assert pending == case.get("expectedPending", []), (case["caseId"], pending)
        if "preferenceScores" in case:
            assert scores == case["preferenceScores"], (case["caseId"], scores)
    for row in rows.values():
        assert system(row["portal"], row["galaxy"]) == int(row["systemAddress"], 16)
        assert int(row["portal"][0], 16) == row["planetIndex"] in row["dissonantPlanets"]
        assert re.fullmatch("0x[0-9A-F]{16}", row["seed"])
    for case in tests["addressCases"]:
        row = rows[case["sampleId"]]
        address = system(case["portal"], row["galaxy"])
        assert (address == int(row["systemAddress"], 16)) == case["sameSystem"]
        assert (int(case["portal"][0], 16) in row["dissonantPlanets"]) == case["planetValidForSearch"]
    # Illustrative independent trials only. Not a probability estimate for
    # a finite, non-repeating selection of actual star systems.
    stats = tests["probabilityCase"]
    miss = (1 - stats["hits"] / stats["total"]) ** stats["batchSize"]
    assert round(100 * (1 - miss), 1) == stats["expectedOneBatchPercent"]
    assert round(100 * (1 - miss ** 3), 1) == stats["expectedThreeBatchesPercent"]
    assert math.ceil(math.log(.05) / math.log(miss)) == stats["expectedBatchesFor95"]
    return dict(presets=len(designs), samples=len(rows), cases=len(tests["presetCases"]),
                portal_checks=len(tests["addressCases"]), windows=shared_checks(designs, rows))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable checks.")
    print("Offline fixture checks passed", check())
