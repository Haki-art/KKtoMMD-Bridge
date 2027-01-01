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
    return build_model(base, outfit, preserve)


def build_model(base, outfit, preserve=True):
    rig = RigBuilder(base, outfit, angle=0, scale=1, preserve_extras=preserve)
    model = pmx.Model(bones=rig.bones, faces=[(0, 1, 2)],
                      materials=[pmx.Material(name="accessory", face_count=3)])
    model.vertices = [rig.final_vertex(v) for v in base.vertices + outfit.vertices]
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

    def test_unused_clothing_objects_under_slot_do_not_break_weighted_siblings(self):
        for root in ("cf_o_root", "cf_o_root 31042"):
            with self.subTest(root=root):
                base, outfit = accessory_source(("N_move 123", "p_o_bodytights", root,
                                                  "bodytights", "n_top_a", "o_bra_a"))
                names = base.bone_names()
                base.bones[names.index(root)].position = (.1, 1.6, .8)
                container = names.index("bodytights")
                base.bones.append(pmx.Bone(name="n_bot_a", parent=container))
                base.bones.append(pmx.Bone(name="o_body_allbodytights_bot_a",
                                           parent=len(base.bones) - 1))
                # A weighted sibling and its unweighted tip follow the objects
                # in the source table. Both indices must survive renumbering.
                parent = names.index("N_move")
                joint = len(base.bones)
                base.bones.append(pmx.Bone(name="joint", parent=parent, position=(.1, 1., .1)))
                base.bones.append(pmx.Bone(name="cf_acs_tip", parent=joint, position=(.1, 1., .2)))
                outfit.vertices[0].bones[0] = joint
                model, summary = build_model(base, outfit)
                saved = self.round_trip(model)
                ids = saved.bone_names()
                dropped = {root, "bodytights", "n_top_a", "o_bra_a", "n_bot_a",
                           "o_body_allbodytights_bot_a"}
                self.assertEqual(set(summary["skipped_clothing_objects"]), dropped)
                self.assertTrue(dropped.isdisjoint(ids))
                carrier = saved.bones[ids.index("p_o_bodytights")]
                self.assertEqual(carrier.parent, ids.index("N_move 123"))
                self.assertIsInstance(carrier.display_connection, tuple)
                for actual, expected in zip(carrier.display_connection, (0., .6, .8)):
                    self.assertAlmostEqual(actual, expected)
                self.assertEqual(saved.bones[ids.index("joint")].display_connection,
                                 ids.index("cf_acs_tip"))
                self.assertEqual(saved.bones[ids.index("cf_acs_tip")].parent, ids.index("joint"))
                self.assertEqual(dict(saved.vertices[0].normalized()),
                                 {ids.index("joint"): .75, ids.index("頭"): .25})

    def test_live_clothing_objects_preserve_the_chain_and_weights(self):
        for owner in ("body", "outfit"):
            for target in ("cf_o_root", "o_bra_a"):
                with self.subTest(owner=owner, target=target):
                    chain = ("p_o_bodytights", "cf_o_root", "bodytights", "n_top_a", "o_bra_a")
                    base, outfit = accessory_source(chain, weighted_leaf=True)
                    for v in outfit.vertices:
                        v.bones[0] = base.bone_names().index(target)
                    if owner == "body":
                        base.vertices, outfit.vertices = outfit.vertices, []
                    model, summary = build_model(base, outfit)
                    saved = self.round_trip(model)
                    ids = saved.bone_names()
                    self.assertEqual(summary["skipped_clothing_objects"], [])
                    parent = "ca_slot07"
                    for name in chain:
                        self.assertEqual(saved.bones[ids.index(name)].parent, ids.index(parent))
                        parent = name
                    self.assertEqual(dict(saved.vertices[0].normalized()),
                                     {ids.index(target): .75, ids.index("頭"): .25})

    def test_unweighted_controls_inside_object_branch_survive(self):
        for child in ("cf_acs_tip", "cf_hair_01", "cf_j_sk_00_01", "joint_tip",
                      "o_acs_pendant", "o_body_hair_00", "o_custom_tip"):
            with self.subTest(child=child):
                model, _ = accessory_model(("p_o_bodytights", "cf_o_root", "bodytights", child))
                names = self.round_trip(model).bone_names()
                self.assertIn(child, names)
                self.assertIn("cf_o_root", names)

    def test_referenced_objects_are_not_considered_unused(self):
        for use in ("ik_target", "ik_link", "append", "external"):
            with self.subTest(use=use):
                base, outfit = accessory_source(("cf_o_root", "bodytights", "o_bra_a"))
                obj = base.bone_names().index("o_bra_a")
                driver = base.bones[-1]
                if use == "ik_target":
                    driver.is_ik, driver.ik_target = True, obj
                elif use == "ik_link":
                    driver.is_ik, driver.ik_links = True, [pmx.IKLink(obj)]
                elif use == "append":
                    driver.additional_transform = (obj, .3)
                else:
                    base.bones[obj].external_key = 0
                model, summary = build_model(base, outfit)
                self.assertEqual(summary["skipped_clothing_objects"], [])
                self.assertIn("o_bra_a", self.round_trip(model).bone_names())

    def test_inactive_and_live_copies_are_handled_independently(self):
        base, outfit = accessory_source(("cf_o_root", "bodytights", "o_bra_a"))
        parent = base.bone_names().index("ca_slot07")
        for name in ("cf_o_root 921", "bodytights 922", "o_bra_a 923"):
            base.bones.append(pmx.Bone(name=name, parent=parent))
            parent = len(base.bones) - 1
        outfit.vertices[0].bones[0] = parent
        model, summary = build_model(base, outfit)
        saved = self.round_trip(model)
        ids = saved.bone_names()
        self.assertEqual(summary["skipped_clothing_objects"], ["cf_o_root", "bodytights", "o_bra_a"])
        self.assertNotIn("cf_o_root", ids)
        self.assertIn("cf_o_root 921", ids)
        self.assertEqual(dict(saved.vertices[0].normalized())[ids.index("o_bra_a 923")], .75)

    def test_switch_off_does_not_introduce_clothing_objects(self):
        model, _ = accessory_model(("cf_o_root", "bodytights", "o_bra_a"),
                                   weighted_leaf=True, preserve=False)
        saved = self.round_trip(model)
        self.assertNotIn("cf_o_root", saved.bone_names())
        self.assertEqual(dict(saved.vertices[0].normalized()), {saved.bone_names().index("頭"): 1.})

    def test_clothing_removal_keeps_the_original_first_child_direction(self):
        for remove_first in (True, False):
            with self.subTest(remove_first=remove_first):
                first, second = ("cf_o_root", "cf_acs_tip") if remove_first else ("cf_acs_tip", "cf_o_root")
                base, outfit = accessory_source(("p_o_bodytights", first))
                names = base.bone_names()
                parent = names.index("p_o_bodytights")
                base.bones[names.index(first)].position = (.1, 1., .5)
                base.bones.append(pmx.Bone(name=second, parent=parent, position=(.1, 2., 0.)))
                model, _ = build_model(base, outfit)
                saved = self.round_trip(model)
                ids = saved.bone_names()
                target = saved.bones[ids.index("p_o_bodytights")].display_connection
                self.assertEqual(target, (0., 0., .5) if remove_first else ids.index("cf_acs_tip"))

    def test_clothing_roots_need_a_real_slot_and_exact_name(self):
        for name in ("cf_o_root_extra", "cf_o_root 123 bad", "cf_s_unknown"):
            with self.subTest(name=name):
                model, _ = accessory_model(("p_o_bodytights", "cf_o_root", name))
                with self.assertRaisesRegex(ValueError, "内部骨骼.*" + name):
                    validate(model, Path("."))
        model, _ = accessory_model(("cf_acs_custom",))
        model.bones.append(pmx.Bone(name="cf_o_root", parent=model.bone_names().index("頭")))
        with self.assertRaisesRegex(ValueError, "内部骨骼.*cf_o_root"):
            validate(model, Path("."))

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
        self.source.mkdir()
        self.converter = Converter(self.source, self.output)

    def write_source(self, leaf, *, outfit_number=0):
        base, outfit = accessory_source(("N_hairback10", leaf))
        outfit_dir = self.source / f"Outfit {outfit_number:02d}"
        outfit_dir.mkdir()
        head = base.bone_names().index("cf_j_head")
        base.vertices = [pmx.Vertex(co=v.co, bones=[head, 0, 0, 0]) for v in outfit.vertices]
        for model, folder in ((base, self.source), (outfit, outfit_dir)):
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

    def test_auto_outfit_with_clothing_root_and_report(self):
        self.write_source("cf_o_root", outfit_number=2)
        path, report = self.converter.run()
        saved = pmx.load(path)
        self.assertTrue(report["preserve_extras"])
        self.assertEqual(report["outfit_number"], 2)
        self.assertIn("N_hairback10", saved.bone_names())
        self.assertNotIn("cf_o_root", saved.bone_names())
        published = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(published["skipped_clothing_objects"], ["cf_o_root"])
        self.assertNotIn("cf_o_root", published["preserved_extra_bones"])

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
