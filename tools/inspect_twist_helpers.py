"""Inspect PMX arm weights, optionally comparing skin response with another PMX.

python tools/inspect_twist_helpers.py model.pmx --reference reference.pmx
Use --skin and --reference-skin to specify material names on other meshes.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx


def surface(model, materials=None):
    """Ignore unused vertices. A single vertex may join two material regions."""
    ids = set()
    first = 0
    for mat in model.materials:
        end = first + mat.face_count // 3
        if not materials or mat.name in materials:
            ids.update(i for face in model.faces[first:end] for i in face)
        first = end
    if not ids:
        raise ValueError(f"No faces found for materials {materials}")
    return ids


def inspect(model):
    counts = Counter()
    totals = Counter()
    for v in surface(model):
        for bone, weight in model.vertices[v].normalized():
            if weight > 1e-5:
                counts[bone] += 1
                totals[bone] += weight
    missing = []
    names = model.bone_names()
    for side in ("左", "右"):
        for limb in ("腕", "手"):
            for suffix in ("", "1", "2", "3"):
                name = side + limb + "捩" + suffix
                if name not in names:
                    missing.append(name)
                    continue
                i = names.index(name)
                bone = model.bones[i]
                if not counts[i]:
                    missing.append(name)
                print(name, "vertices", counts[i], "weight", round(totals[i], 3),
                      "parent", names[bone.parent] if bone.parent >= 0 else None,
                      "append", bone.additional_transform, "layer", bone.layer,
                      "position", tuple(round(x, 4) for x in bone.position))
    return missing


def samples(model, skin, side, limb):
    """Return (length fraction, weighted rotation fraction) on skin only."""
    names = model.bone_names()
    start, end = ("腕", "ひじ") if limb == "腕" else ("ひじ", "手首")
    parent = names.index(side + start)
    a = model.bones[parent].position
    b = model.bones[names.index(side + end)].position
    axis = [y - x for x, y in zip(a, b)]
    length2 = sum(x*x for x in axis)
    if length2 <= 1e-12:
        raise ValueError(f"Zero length segment: {side}{start}")
    master = names.index(side + limb + "捩")
    factors = {parent: 0., master: 1.}
    for suffix in ("1", "2", "3"):
        j = names.index(side + limb + "捩" + suffix)
        helper = model.bones[j]
        link = helper.additional_transform
        if not helper.has_additional_rotate or not link or link[0] != master:
            raise ValueError(f"Invalid append rotation: {helper.name}")
        factors[j] = link[1]

    for i in skin:
        v = model.vertices[i]
        pairs = [(j, w) for j, w in v.normalized() if j in factors]
        share = sum(w for _, w in pairs)
        if share <= .5:
            continue
        rel = [x - y for x, y in zip(v.co, a)]
        t = sum(x*y for x, y in zip(axis, rel)) / length2
        if .15 <= t < .86 and sum((x-t*y)**2 for x, y in zip(rel, axis)) < .25**2 * length2:
            yield t, sum(factors[j]*w for j, w in pairs) / share


def reference_rings(points):
    """Average nearby reference vertices so dense seams don't dominate."""
    groups = []
    for t, w in sorted(points):
        if not groups or t - groups[-1][0][0] > .045:
            groups.append([])
        groups[-1].append((t, w))
    return [(mean(t for t, _ in group), mean(w for _, w in group)) for group in groups]


def compare(model, skin, reference, ref_skin):
    for side in ("左", "右"):
        for limb in ("腕", "手"):
            rings = reference_rings(samples(reference, ref_skin, side, limb))
            errors = []
            for t, weight in samples(model, skin, side, limb):
                if .2 <= t <= .8:
                    for (x, a), (y, b) in zip(rings, rings[1:]):
                        if x <= t <= y:
                            expected = a + (b - a) * (t - x) / (y - x)
                            errors.append(abs(weight - expected))
                            break
            if not errors:
                raise ValueError(f"No overlapping skin samples: {side}{limb}")
            print(side + limb + "捩", "matched", len(errors),
                  f"mean absolute difference {100*mean(errors):.3f} percentage points")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--skin", nargs="+", default=["cf_m_body"])
    parser.add_argument("--reference-skin", nargs="+", default=["Skin", "Arm"])
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    model = pmx.load(args.model, stop_after_bones=True)
    missing = inspect(model)
    if missing:
        raise SystemExit("Missing or unweighted twists: " + ", ".join(missing))
    if args.reference:
        reference = pmx.load(args.reference, stop_after_bones=True)
        compare(model, surface(model, args.skin),
                reference, surface(reference, args.reference_skin))


if __name__ == "__main__":
    main()
