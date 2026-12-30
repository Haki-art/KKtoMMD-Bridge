"""Arm skinning regressions. Run with python tools/test_arm_twist.py."""
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx
from kktommdbridge.convert import validate
from kktommdbridge.rig import RigBuilder, SOURCE_TO_STANDARD


def make_rig(angle=0, scale=1):
    """Two mirrored unit-length limbs on a minimal KKBP skeleton."""
    base = pmx.Model()
    base.bones = [pmx.Bone(name=n, position=(0., 1., 0.)) for n in SOURCE_TO_STANDARD]
    bones = {b.name: i for i, b in enumerate(base.bones)}
    for side, sign in (("L", 1), ("R", -1)):
        arm, elbow, hand = [bones[f"cf_j_{name}_{side}"]
                            for name in ("arm00", "forearm01", "hand")]
        base.bones[elbow].parent = arm
        base.bones[hand].parent = elbow
        for j, index in enumerate((arm, elbow, hand), 1):
            base.bones[index].position = (sign * j, 1., 0.)
        for name in ("arm01", "arm02", "arm03", "forearm01", "forearm02", "wrist"):
            parent = arm if name.startswith("arm") else elbow
            base.bones.append(pmx.Bone(name=f"cf_s_{name}_{side}", parent=parent))
    return RigBuilder(base, None, angle=angle, scale=scale)


def vertex(rig, t, weights, side="L", depth=0.):
    # Place the sample on the posed arm so projection also tests rotation and scale.
    arm, elbow = [rig.pos(f"cf_j_{n}_{side}") for n in ("arm00", "forearm01")]
    x, y, z = (a + t * (b - a) for a, b in zip(arm, elbow))
    source = pmx.Vertex(co=(x, y, z + depth),
                        bones=[rig.by_name[n] for n in weights],
                        weights=list(weights.values()))
    return rig.final_vertex(source)


def influences(rig, v):
    return {rig.bones[b].name: w for b, w in v.normalized()}


class ArmTwistTest(unittest.TestCase):
    def setUp(self):
        self.rig = make_rig()

    def check_weights(self, t, source, expected):
        v = vertex(self.rig, t, source)
        actual = influences(self.rig, v)
        self.assertEqual(set(actual), set(expected))
        self.assertAlmostEqual(sum(v.weights), 1.)
        for bone, weight in expected.items():
            self.assertAlmostEqual(actual[bone], weight, places=5, msg=bone)

    def test_reference_rings(self):
        self.check_weights(.182, {"cf_s_arm01_L": .95, "cf_j_shoulder_L": .05},
                           {"左腕": .85, "左腕捩1": .10, "左肩": .05})
        self.check_weights(.494, {"cf_s_arm02_L": 1.}, {"左腕捩1": .15, "左腕捩2": .85})
        self.check_weights(.832, {"cf_s_arm03_L": 1.}, {"左腕捩3": .45, "左腕捩": .55})
        self.check_weights(1.420, {"cf_s_forearm01_L": 1.}, {"左手捩1": .5, "左手捩2": .5})
        self.check_weights(1.663, {"cf_s_forearm02_L": 1.}, {"左手捩2": .25, "左手捩3": .75})
        self.check_weights(1.814, {"cf_s_wrist_L": 1.}, {"左手捩3": .5, "左手捩": .5})
        self.check_weights(1.968, {"cf_s_wrist_L": 1.}, {"左手捩": .7, "左手首": .3})

    def test_external_influences_survive_bdef4_limit(self):
        self.check_weights(.494, {"cf_s_arm01_L": .7, "cf_j_shoulder_L": .18,
                                  "cf_j_spine03": .11, "cf_j_spine01": .01},
                           {"左腕捩2": .7, "左肩": .18, "上半身2": .11, "上半身": .01})
        self.check_weights(1.968, {"cf_s_wrist_L": .8, "cf_j_thumb01_L": .2},
                           {"左手捩": .56, "左手首": .24, "左親指０": .2})

    def test_hand_and_non_arm_weights_are_untouched(self):
        self.check_weights(1.85, {"cf_j_hand_L": .6, "cf_j_thumb01_L": .4},
                           {"左手首": .6, "左親指０": .4})
        self.check_weights(2.2, {"cf_s_wrist_L": 1.}, {"左手首": 1.})
        self.check_weights(.494, {"cf_j_head": 1.}, {"頭": 1.})
        self.check_weights(.494, {"cf_s_arm02_L": .1, "cf_j_spine03": .9},
                           {"左腕": .1, "上半身2": .9})

    def test_elbow_depth_and_sleeve_alignment(self):
        def sample(depth, ring):
            v = vertex(self.rig, 1.02, {ring: 1.}, depth=depth)
            return influences(self.rig, v)

        front = sample(-.08, "cf_s_forearm01_L")
        back = sample(.16, "cf_s_arm03_L")
        self.assertGreater(back["左腕捩"], front["左腕捩"])
        self.assertEqual(front, sample(-.08, "cf_j_forearm01_L"))
        self.assertEqual(back, sample(.16, "cf_j_arm00_L"))
        self.assertEqual(back, sample(.30, "cf_s_arm03_L"))

    def test_continuous_normalized_mirrored_weights(self):
        for angle, scale in ((0, 1), (37.5, 12.5), (75, 10)):
            rig = make_rig(angle, scale)
            previous = {}
            for i in range(2101):
                t = i / 1000.
                ring = "arm02" if t < 1. else "forearm02"
                left = vertex(rig, t, {f"cf_s_{ring}_L": 1.})
                right = vertex(rig, t, {f"cf_s_{ring}_R": 1.}, side="R")
                a = influences(rig, left)
                b = influences(rig, right)
                self.assertLessEqual(len(a), 4)
                self.assertAlmostEqual(sum(left.weights), 1.)
                self.assertTrue(all(math.isfinite(w) and 0. <= w <= 1. for w in left.weights))
                self.assertEqual(len(a), len(b))
                for n, w in a.items():
                    self.assertTrue(n.startswith("左"))
                    self.assertAlmostEqual(w, b["右" + n[1:]], places=6)
                if previous:
                    delta = sum(abs(previous.get(n, 0.) - a.get(n, 0.)) for n in previous | a)
                    self.assertLess(delta, .05, (t, previous, a))
                previous = a

    def test_pmx_round_trip_has_all_sixteen_twists(self):
        rig = self.rig
        model = pmx.Model(bones=rig.bones)
        for side in ("L", "R"):
            for t in (.258, .494, .644, .832, 1.267, 1.42, 1.663, 1.814, 1.968):
                ring = "arm02" if t < 1. else "forearm01"
                model.vertices.append(vertex(rig, t, {f"cf_s_{ring}_{side}": 1.}, side))
        model.faces = [(i, i + 1, i + 2) for i in range(0, len(model.vertices), 3)]
        model.materials = [pmx.Material(name="skin", face_count=len(model.faces) * 3)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.pmx"
            pmx.save(path, model)
            saved = pmx.load(path)
            report = validate(saved, path.parent)
        names = saved.bone_names()
        counts = report["twist_weighted_vertices"]
        self.assertEqual(len(counts), 16)
        for prefix in ("左", "右"):
            for limb, child in (("腕", "ひじ"), ("手", "手首")):
                master = prefix + limb + "捩"
                index = names.index(master)
                self.assertEqual(saved.bones[names.index(prefix + child)].parent, index)
                self.assertAlmostEqual(sum(x*x for x in saved.bones[index].axis), 1.)
                self.assertGreater(counts[master], 0)
                for i in (1, 2, 3):
                    name = master + str(i)
                    helper = saved.bones[names.index(name)]
                    self.assertTrue(helper.has_additional_rotate)
                    self.assertEqual(helper.parent, saved.bones[index].parent)
                    self.assertEqual(helper.additional_transform, (index, i / 4))
                    self.assertGreater(counts[name], 0)

    def test_bones_alone_do_not_count_as_weights(self):
        # Reproduce the old failure: every helper still exists and has an
        # append rotation, yet the entire mesh is assigned to the parent.
        model = pmx.Model(bones=self.rig.bones, faces=[(0, 1, 2)],
                          materials=[pmx.Material(name="skin", face_count=3)])
        arm = self.rig.final_index["左腕"]
        model.vertices = [pmx.Vertex(co=co, bones=[arm, 0, 0, 0])
                          for co in ((1., 1., 0.), (2., 1., 0.), (2., 1., .2))]
        counts = validate(model, Path("."))["twist_weighted_vertices"]
        self.assertEqual(len(counts), 16)
        self.assertFalse(any(counts.values()))


if __name__ == "__main__":
    unittest.main()
