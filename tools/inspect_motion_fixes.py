"""Read-only structural checks for a Bridge 2.0 export, before VMD playback."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx


def inspect(model):
    """Check the serialized rig and iris offsets, without using report.json."""
    ids = {b.name: i for i, b in enumerate(model.bones)}
    bones = {b.name: b for b in model.bones}
    result = {"errors": [], "legs": {}, "eyes": {}}
    errors = result["errors"]
    for side in "左右":
        cancel = "腰キャンセル" + side
        leg, knee, ankle, toe, foot_ik, toe_ik = [
            side + suffix for suffix in ("足", "ひざ", "足首", "つま先", "足ＩＫ", "つま先ＩＫ")
        ]
        needed = ["腰", "下半身", cancel, leg, knee, ankle, toe, foot_ik, toe_ik]
        missing = [name for name in needed if name not in ids]
        if missing:
            errors.append("Missing bones: " + ", ".join(missing))
            continue
        b = bones[cancel]
        if not (b.parent == ids["下半身"] and bones[leg].parent == ids[cancel]
                and b.has_additional_rotate and not b.has_additional_location
                and b.additional_transform == (ids["腰"], -1.0)):
            errors.append(cancel + ": expected -1 rotation from 腰 under 下半身")

        ik = bones[toe_ik]
        if not (ik.is_ik and ik.parent == ids[foot_ik] and ik.ik_target == ids[toe]
                and [link.target for link in ik.ik_links] == [ids[ankle]] and ik.ik_loop == 3):
            errors.append(toe_ik + ": expected a three-pass single ankle link")
        hip, k, a, tip = [bones[n].position for n in (leg, knee, ankle, toe)]
        reach = math.dist(a, tip)
        target = math.dist(a, ik.position)
        limit = min(.23 * (math.dist(hip, k) + math.dist(k, a)), 2 * reach)
        drop = a[1] - tip[1]
        expected = reach
        if tip[1] > 0 and drop > 1e-8:
            expected = max(reach, min(limit, reach * a[1] / drop))
        if (reach <= 1e-8 or not math.isclose(target, expected, rel_tol=1e-5, abs_tol=1e-6)
                or not math.isclose(target, reach + math.dist(tip, ik.position),
                                    rel_tol=1e-5, abs_tol=1e-6)):
            errors.append(toe_ik + ": check the control distance and neutral direction")
        result["legs"][side] = {"waist": b.additional_transform, "loops": ik.ik_loop,
                                "ankle_to_toe": reach, "ankle_to_control": target}

    iris = set()
    start = 0
    for mat in model.materials:
        end = start + mat.face_count // 3
        if "hitomi" in mat.name.lower():
            for tri in model.faces[start:end]:
                iris.update(tri)
        start = end
    if not iris or "左目" not in bones or "右目" not in bones:
        errors.append("Cannot identify both eyes and the hitomi material")
        return result
    left_x = bones["左目"].position[0]
    by_side = {s: {i for i in iris if model.vertices[i].co[0] * left_x * sign > 0}
               for s, sign in (("左", 1), ("右", -1))}
    if not all(by_side.values()):
        errors.append("Missing iris vertices on one side")
    keys = {m.name: m for m in model.morphs if m.type == 1}
    for name, sides in (("まばたき", "左右"), ("笑い", "左右"), ("ぎゅっ", "左右"),
                        ("ウィンク", "左"), ("ウィンク右", "右")):
        if name not in keys:
            errors.append("Missing vertex morph: " + name)
            continue
        moved = {o.index for o in keys[name].offsets if o.index in iris and o.offset[2] > 0}
        required = set().union(*(by_side[s] for s in sides))
        result["eyes"][name] = {"retracted": len(moved), "expected": len(required)}
        if moved != required:
            errors.append(name + ": missing or wrong-side iris retraction")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    try:
        result = inspect(pmx.load(args.model))
    except (pmx.PmxError, OSError, ValueError, IndexError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["errors"]))


if __name__ == "__main__":
    sys.exit(main())
