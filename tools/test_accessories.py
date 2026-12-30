"""Accessory regression tests. Run with python tools/test_accessories.py."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx
from kktommdbridge.convert import Converter, validate
from kktommdbridge.rig import RigBuilder, SOURCE_TO_STANDARD, is_accessory_bone


def accessory_source(chain, *, weighted_leaf=False):
    """Build a minimal KKBP head slot with skinning supplied by the outfit."""
    base = pmx.Model()
    base.bones = [pmx.Bone(name=n, position=(0., 1., 0.)) for n in SOURCE_TO_STANDARD]
    head = base.bone_names().index("cf_j_head")
    parent = head
    for name in ("a_n_headside", "ca_slot07", *chain):
        base.bones.append(pmx.Bone(name=name, parent=parent, position=(.1, 1., 0.)))
        parent = len(base.bones) - 1
    target = parent
    if not weighted_leaf:
        # An unweighted ribbon still belongs to the preserved slot subtree.
        base.bones.append(pmx.Bone(name="N_move", parent=base.bone_names().index("ca_slot07")))
        target = len(base.bones) - 1
    outfit = pmx.Model(bones=base.bones)
    for co in ((0., 1., 0.), (.1, 1., 0.), (0., 1., .1)):
        outfit.vertices.append(pmx.Vertex(co=co, weight_type=1, bones=[target, head, 0, 0],
                                          weights=[.75, .25, 0., 0.]))
    return base, outfit


def accessory_model(chain, *, weighted_leaf=False, preserve=True):
    base, outfit = accessory_source(chain, weighted_leaf=weighted_leaf)
    rig = RigBuilder(base, outfit, angle=0, scale=1, preserve_extras=preserve)
    model = pmx.Model(bones=rig.bones, faces=[(0, 1, 2)],
                      materials=[pmx.Material(name="accessory", face_count=3)])
    model.vertices = [rig.final_vertex(v) for v in outfit.vertices]
    return model, rig.summary()


class AccessoryTest(unittest.TestCase):
    def round_trip(self, model):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.pmx"
            pmx.save(path, model)
            saved = pmx.load(path)
            validate(saved, path.parent)
            return saved

    def test_unweighted_ribbons_keep_slot_and_parents(self):
        for chain in (("N_hairback10", "cf_hair_10_b_01", "cf_acs_10_ribon_00"),
                      ("N_hairside02_r", "cf_acs_02_ribon_00_r"),
                      ("N_hairside02_l", "cf_acs_02_ribon_00_l")):
            with self.subTest(chain=chain):
                model, summary = accessory_model(chain)
                saved = self.round_trip(model)
                names = saved.bone_names()
                parent = "頭"
                for name in ("a_n_headside", "ca_slot07", *chain):
                    self.assertEqual(saved.bones[names.index(name)].parent, names.index(parent))
                    parent = name
                self.assertEqual(summary["preserved_accessory_bones"], 4)
                self.assertEqual(dict(saved.vertices[0].normalized()),
                                 {names.index("N_move"): .75, names.index("頭"): .25})

    def test_only_leaf_weighted_still_activates_preservation(self):
        leaf = "cf_acs_custom"
        model, summary = accessory_model(("joint", leaf), weighted_leaf=True)
        saved = self.round_trip(model)
        names = saved.bone_names()
        self.assertEqual(saved.bones[names.index(leaf)].parent, names.index("joint"))
        self.assertEqual(summary["preserved_accessory_bones"], 3)
        self.assertEqual(dict(saved.vertices[0].normalized()),
                         {names.index(leaf): .75, names.index("頭"): .25})

    def test_switch_off_folds_to_retained_hair(self):
        leaf = "cf_acs_custom"
        model, _ = accessory_model(("N_hairback10", leaf), weighted_leaf=True, preserve=False)
        saved = self.round_trip(model)
        names = saved.bone_names()
        self.assertNotIn(leaf, names)
        self.assertIn("N_hairback10", names)
        self.assertEqual(dict(saved.vertices[0].normalized()),
                         {names.index("N_hairback10"): .75, names.index("頭"): .25})

    def test_detached_ribbon_is_rejected(self):
        model, _ = accessory_model(("cf_acs_custom",))
        names = model.bone_names()
        model.bones[names.index("cf_acs_custom")].parent = names.index("頭")
        with self.assertRaisesRegex(ValueError, "内部骨骼.*cf_acs_custom"):
            validate(model, Path("."))

    def test_unrelated_internal_bones_still_rejected_in_slot(self):
        for name in ("cf_s_head", "cf_d_face", "p_cf_body", "ct_test"):
            with self.subTest(name=name):
                model, _ = accessory_model(("cf_acs_custom",))
                model.bones.append(pmx.Bone(name=name, parent=model.bone_names().index("ca_slot07")))
                with self.assertRaisesRegex(ValueError, "内部骨骼.*" + name):
                    validate(model, Path("."))

    def test_parent_walk_stops_on_invalid_indices_and_cycles(self):
        for parent in (-1, 99, 0, 1):
            with self.subTest(parent=parent):
                bones = [pmx.Bone(name="cf_acs_custom", parent=1),
                         pmx.Bone(name="joint", parent=parent)]
                self.assertFalse(is_accessory_bone(bones, 0))


class AccessoryExportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "source"
        self.output = Path(temp.name) / "converted" / "model"
        (self.source / "Outfit 00").mkdir(parents=True)
        self.converter = Converter(self.source, self.output)

    def write_source(self, leaf):
        base, outfit = accessory_source(("N_hairback10", leaf))
        head = base.bone_names().index("cf_j_head")
        base.vertices = [pmx.Vertex(co=v.co, bones=[head, 0, 0, 0]) for v in outfit.vertices]
        for model, folder in ((base, self.source), (outfit, self.source / "Outfit 00")):
            model.faces = [(0, 1, 2)]
            model.materials = [pmx.Material(name="ribbon", face_count=3)]
            pmx.save(folder / "model.pmx", model)
            (folder / "ribbon.png").write_bytes(b"texture")

    def test_complete_export_with_report_and_textures(self):
        self.write_source("cf_acs_10_ribon_00")
        path, report = self.converter.run()
        self.assertEqual(path, self.output / "model.pmx")
        saved = pmx.load(path)
        self.assertIn("cf_acs_10_ribon_00", saved.bone_names())
        self.assertTrue(saved.textures)
        for texture in saved.textures:
            self.assertEqual((self.output / texture).read_bytes(), b"texture")
        published = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(published["bones"], report["bones"])
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_rejected_helper_leaves_no_result(self):
        self.write_source("cf_s_invalid_helper")
        with self.assertRaisesRegex(ValueError, "内部骨骼.*cf_s_invalid_helper"):
            self.converter.run()
        self.assertFalse(self.converter.report)
        self.assertEqual(list(self.output.parent.iterdir()), [])
        self.assertTrue((self.source / "model.pmx").is_file())

    def test_existing_result_is_untouched(self):
        self.write_source("cf_acs_10_ribon_00")
        self.output.mkdir(parents=True)
        original = self.output / "model.pmx"
        original.write_bytes(b"previous result")
        with self.assertRaises(FileExistsError):
            self.converter.run()
        self.assertEqual(original.read_bytes(), b"previous result")
        self.assertEqual(list(self.output.iterdir()), [original])


if __name__ == "__main__":
    unittest.main()
