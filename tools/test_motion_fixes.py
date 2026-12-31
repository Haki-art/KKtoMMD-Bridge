"""PMX playback regressions. Run with python tools/test_motion_fixes.py."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx
from kktommdbridge.convert import Converter
from kktommdbridge.rig import RigBuilder, SOURCE_TO_STANDARD, _toe_ik_position
from tools.inspect_motion_fixes import inspect as inspect_export


def make_legs(scale=1.0):
    base = pmx.Model(bones=[pmx.Bone(name=n, position=(0., 1., 0.))
                            for n in SOURCE_TO_STANDARD])
    names = base.bone_names()
    for side, x in (("L", .1), ("R", -.1)):
        for suffix, y, z in (("thigh00", 1., 0.), ("leg01", .55, -.02),
                             ("leg03", .09, 0.), ("toes", .03, -.08)):
            base.bones[names.index(f"cf_j_{suffix}_{side}")].position = (x, y, z)
    rig = RigBuilder(base, None, angle=0, scale=scale)
    return pmx.loads(pmx.dumps(pmx.Model(bones=rig.bones)))


class LegPlaybackTest(unittest.TestCase):
    def test_cancel_inheritance_round_trip(self):
        model = make_legs()
        ids = model.bone_names()
        for side in "左右":
            i = ids.index("腰キャンセル" + side)
            bone = model.bones[i]
            self.assertEqual(bone.parent, ids.index("下半身"))
            self.assertTrue(bone.has_additional_rotate)
            self.assertFalse(bone.has_additional_location)
            self.assertEqual(bone.additional_transform, (ids.index("腰"), -1.))
            self.assertEqual(model.bones[ids.index(side + "足")].parent, i)

    def test_toe_control_round_trip(self):
        for scale in (1., 12.5, 100.):
            model = make_legs(scale)
            ids = model.bone_names()
            for side in "左右":
                toe = model.bones[ids.index(side + "つま先")]
                control = model.bones[ids.index(side + "つま先ＩＫ")]
                ankle = model.bones[ids.index(side + "足首")]
                self.assertTrue(control.is_ik)
                self.assertEqual(control.ik_loop, 3)
                self.assertEqual(control.parent, ids.index(side + "足ＩＫ"))
                self.assertEqual(control.ik_target, ids.index(side + "つま先"))
                self.assertEqual([p.target for p in control.ik_links], [toe.parent])
                self.assertEqual(toe.parent, ids.index(side + "足首"))
                self.assertAlmostEqual(control.position[1], 0.)
                self.assertAlmostEqual(control.position[2] / scale, -.12)
                self.assertAlmostEqual(toe.position[2] / scale, -.08)
                self.assertAlmostEqual(toe.position[1] / scale, .03)
                for a, t, g in zip(ankle.position, toe.position, control.position):
                    self.assertAlmostEqual((g-a)/scale, 1.5*(t-a)/scale, places=6)
                # A toe translation of one original foot length must no longer
                # place the goal at the ankle (an undefined look direction).
                self.assertGreater(math.dist(toe.position, control.position), .04 * scale)

    def test_guard_empty_reversed_and_grounded_chains(self):
        ankle = (0., .1, 0.)
        for toe in (ankle, (0., .1, -.1), (0., .12, -.1),
                    (0., 0., -.1), (0., -.01, -.1)):
            self.assertEqual(_toe_ik_position((0., 1., 0.), (0., .5, 0.), ankle, toe), toe)
        toe = (0., .05, -.1)
        self.assertEqual(_toe_ik_position(ankle, ankle, ankle, toe), toe)

    def test_high_heel_and_nearly_flat_rays_are_bounded(self):
        a = (0., .3, 0.)
        for z in (-.001, -.15, -.3):
            toe = (0., .299999, z)
            g = _toe_ik_position((0., 1.3, 0.), (0., .8, 0.), a, toe)
            d = math.dist(a, toe)
            self.assertGreaterEqual(math.dist(a, g), d - 1e-9)
            self.assertLessEqual(math.dist(a, g), max(d, min(.23, 2 * d)) + 1e-9)

    def test_forward_and_reverse_steps_do_not_cross_ankle(self):
        ankle = (0., .09, 0.)
        toe = (0., .03, -.08)
        target = _toe_ik_position((0., 1., 0.), (0., .55, -.02), ankle, toe)
        axis = tuple(y - x for x, y in zip(ankle, toe))

        def projected_length(p, shift):
            return sum((y - x - shift * d) * d for x, y, d in zip(ankle, p, axis))

        # Two adjacent translations on either side of the original radius.
        self.assertLess(projected_length(toe, .95) * projected_length(toe, 1.05), 0.)
        for shift in (.95, 1.05):
            self.assertGreater(projected_length(target, shift), 0.)


def eye_model(scale=1., mirror=False):
    """Mirrored sclera patches with a flat iris just inside each sphere."""
    centers = [(-.5 if mirror else .5) * scale, (.5 if mirror else -.5) * scale]
    model = pmx.Model(bones=[pmx.Bone(name="頭")] +
                      [pmx.Bone(name=s+"目", position=(x, 0., 0.))
                       for s, x in zip("左右", centers)])
    groups = {}
    for name in ("sirome", "hitomi"):
        start = len(model.faces)
        for idx, (side, cx) in enumerate(zip("左右", centers)):
            first = len(model.vertices)
            for y in (-.12, 0., .12):
                for x in (-.12, 0., .12):
                    z = -math.sqrt(.2**2 - x * x - y * y) if name == "sirome" else -.15
                    model.vertices.append(pmx.Vertex(co=(cx + x * scale, y * scale, z * scale),
                                                      bones=[idx + 1, 0, 0, 0]))
            groups[side, name] = set(range(first, first + 9))
            for i in (first, first + 1, first + 3, first + 4):
                model.faces.extend(((i, i + 1, i + 3), (i + 1, i + 4, i + 3)))
        model.materials.append(pmx.Material(name="cf_m_" + name + "_00",
                                           face_count=(len(model.faces) - start) * 3))
    for name in ("まばたき", "笑い", "ぎゅっ", "ウィンク", "ウィンク右", "じと目", "あ"):
        model.morphs.append(pmx.Morph(name=name, category=3 if name == "あ" else 2))
    return model, groups


class EyeClosureTest(unittest.TestCase):
    def test_full_blink_hides_iris_behind_original_lid_plane(self):
        model, groups = eye_model()
        conv = Converter(Path("."), Path("."), scale=1.)
        # The lid at z=-.16 covered the original flat iris at z=-.15.
        plane = -.16
        iris = groups["左", "hitomi"] | groups["右", "hitomi"]
        shifts = conv._fix_eye_geometry(model, model)
        self.assertLess(min(model.vertices[i].co[2] for i in iris), plane)
        conv._add_eye_closure_depth(model, shifts)
        saved = pmx.loads(pmx.dumps(model))
        blink = next(m for m in saved.morphs if m.name == "まばたき")
        offsets = {o.index: o.offset for o in blink.offsets}
        for i in iris:
            self.assertGreater(saved.vertices[i].co[2] + offsets[i][2], plane)

    def test_closure_round_trip_and_wink_isolation(self):
        for mirror in (False, True):
            model, groups = eye_model(mirror=mirror)
            conv = Converter(Path("."), Path("."), scale=1.)
            shifts = conv._fix_eye_geometry(model, model)
            neutral = [v.co for v in model.vertices]
            conv._add_eye_closure_depth(model, shifts)
            self.assertEqual(neutral, [v.co for v in model.vertices])
            saved = pmx.loads(pmx.dumps(model))
            keys = {m.name: {o.index: o.offset for o in m.offsets} for m in saved.morphs}
            for side, wink in (("左", "ウィンク"), ("右", "ウィンク右")):
                self.assertEqual(set(keys[wink]), groups[side, "hitomi"] | groups[side, "sirome"])
                for i in groups[side, "hitomi"]:
                    self.assertEqual(keys[wink][i][:2], (0., 0.))
                    self.assertGreater(keys[wink][i][2], 0.)
                    self.assertEqual(saved.bones[saved.vertices[i].bones[0]].name, side+"目")
                for i in groups[side, "sirome"]:
                    self.assertEqual(saved.bones[saved.vertices[i].bones[0]].name, "頭")
            for name in ("まばたき", "笑い"):
                self.assertEqual(keys[name], {**keys["ウィンク"], **keys["ウィンク右"]})
            self.assertEqual(keys["ぎゅっ"].keys(), keys["まばたき"].keys())
            for i, delta in keys["ぎゅっ"].items():
                self.assertGreaterEqual(delta[2], keys["まばたき"][i][2])
            self.assertFalse(keys["じと目"])
            self.assertFalse(keys["あ"])

    def test_scale_and_shared_white_offset(self):
        results = []
        for scale in (1., 12.5, 100.):
            model, groups = eye_model(scale)
            conv = Converter(Path("."), Path("."), scale=scale)
            shifts = conv._fix_eye_geometry(model, model)
            white = min(groups["左", "sirome"])
            iris = min(groups["左", "hitomi"])
            eye = shifts["左"]
            results.append([eye.depth / scale, eye.squeeze_depth / scale])
            blink = model.morphs[0]
            blink.offsets = [pmx.VertexMorphOffset(white, (.1, .2, .3))]
            conv._add_eye_closure_depth(model, shifts)
            self.assertGreater(eye.depth, 0.0)
            found = {o.index: o.offset for o in blink.offsets}
            self.assertEqual(found[white], (.1, .2, .3 + eye.depth))
            # At half closure the two layers must keep their relative depth,
            # apart from the sclera's original, authored movement.
            self.assertAlmostEqual(.5 * (found[white][2] - found[iris][2]), .15)
        for result in results[1:]:
            for new, base in zip(result, results[0]):
                self.assertAlmostEqual(new, base)

    def test_optional_neutral_blink_does_not_suppress_closure(self):
        model, groups = eye_model()
        conv = Converter(Path("."), Path("."), scale=1., eye_default=True)
        conv._default_eye_blink_fraction = lambda: .19
        shifts = conv._fix_eye_geometry(model, model)
        i = min(groups["左", "sirome"])
        point = model.vertices[i].co
        blink = model.morphs[0]
        blink.offsets = [pmx.VertexMorphOffset(i, (0., -.1, .01))]
        conv._apply_game_default_eyes(model)
        basis = model.vertices[i].co
        conv._add_eye_closure_depth(model, shifts)
        self.assertAlmostEqual(basis[2], point[2] + .0019)
        delta = next(o.offset for o in blink.offsets if o.index == i)
        self.assertAlmostEqual(basis[1] + delta[1], point[1] - .1)
        self.assertAlmostEqual(basis[2] + delta[2], point[2] + .01 + shifts["左"].depth)

    def test_incomplete_export_skips_only_unavailable_eye(self):
        model, groups = eye_model()
        conv = Converter(Path("."), Path("."))
        self.assertEqual(conv._fix_eye_geometry(model, pmx.Model()), {})
        for i in groups["右", "sirome"]:
            model.vertices[i].co = (-.5, 0., 0.)
        shifts = conv._fix_eye_geometry(model, model)
        self.assertEqual(set(shifts), {"左"})
        conv._add_eye_closure_depth(model, shifts)
        self.assertFalse(next(m.offsets for m in model.morphs if m.name == "ウィンク右"))

    def test_baked_default_winks_compose_independently(self):
        for mirrored in (False, True):
            model, groups = eye_model(mirror=mirrored)
            conv = Converter(Path("."), Path("."), scale=1., eye_default=True)
            conv._default_eye_blink_fraction = lambda: .16
            shifts = conv._fix_eye_geometry(model, model)
            left, right = [min(groups[side, "sirome"]) for side in "左右"]
            initial = {i: model.vertices[i].co[1] for i in (left, right)}
            for key in model.morphs:
                indices = {"まばたき": [left, right], "ウィンク": [left],
                           "ウィンク右": [right]}.get(key.name, [])
                key.offsets = [pmx.VertexMorphOffset(i, (0., -.1, 0.)) for i in indices]
            conv._apply_game_default_eyes(model)
            conv._add_eye_closure_depth(model, shifts)
            saved = pmx.loads(pmx.dumps(model))
            keys = {m.name: {o.index: o.offset for o in m.offsets} for m in saved.morphs}
            self.assertNotIn(right, keys["ウィンク"])
            self.assertNotIn(left, keys["ウィンク右"])
            for i, weight in ((left, .2), (right, 1.)):
                y = saved.vertices[i].co[1]
                for name, value in (("ウィンク", .2), ("ウィンク右", 1.)):
                    y += keys[name].get(i, (0., 0., 0.))[1] * value
                self.assertAlmostEqual(y, initial[i] - .1 * (.16 + .84 * weight))


class ExportInspectionTest(unittest.TestCase):
    def test_inspector_rejects_each_regression_after_serialization(self):
        model, groups = eye_model()
        rig = make_legs()
        names = rig.bone_names()
        for b in model.bones:
            rig.bones[names.index(b.name)].position = b.position
        model.bones = rig.bones
        conv = Converter(Path("."), Path("."), scale=1.)
        conv._add_eye_closure_depth(model, conv._fix_eye_geometry(model, model))
        data = pmx.dumps(model)
        self.assertEqual(inspect_export(pmx.loads(data))["errors"], [])

        def broken(name, attr, value):
            instance = pmx.loads(data)
            setattr(instance.bones[names.index(name)], attr, value)
            errors = inspect_export(instance)["errors"]
            self.assertTrue(any(name in error for error in errors), errors)

        broken("腰キャンセル右", "additional_transform", (names.index("腰"), 1.))
        broken("左つま先ＩＫ", "ik_loop", 50)
        broken("左つま先ＩＫ", "position", model.bones[names.index("左つま先")].position)
        saved = pmx.loads(data)
        wink = next(m for m in saved.morphs if m.name == "ウィンク")
        iris = next(o for o in wink.offsets if o.index in groups["左", "hitomi"])
        iris.index = min(groups["右", "hitomi"])
        errors = inspect_export(saved)["errors"]
        self.assertTrue(any("ウィンク" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
