"""High-level Koikatsu KKBP export -> MMD-ready PMX conversion."""
from __future__ import annotations

import json
import math
import re
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from . import pmx
from .rig import FINGER_BASE, RigBuilder, is_accessory_bone
from .texproc import apply_alpha_mask, bpy_available

# Materials which only carry helper geometry / hidden layers in the game.
# Keeping them would produce stray polygons or doubled translucent layers.
HIDDEN_MATERIAL = re.compile(r"(bonelyfans|gageye|namida|eyeline_kage|^m_mask)", re.I)

# Faces with these parts are better without MMD's toon edge: a black outline
# around transparent cards looks like a dirty frame.
NO_EDGE = ("eyeline", "mayuge", "noseline", "tooth", "tang", "hitomi",
           "sirome", "eyebrow", "lash", "tear")

# source morph groups (all carry the same expression suffix)
EYE_GROUPS = {"eye_face", "eye_nose", "eye_siroL", "eye_siroR", "eye_line_u", "eye_line_l"}
MOUTH_GROUPS = {"kuti_face", "kuti_nose", "kuti_ha", "kuti_sita"}
BROW_GROUPS = {"mayuge"}
_CLOSING_EYES = {"まばたき": "左右", "笑い": "左右", "ぎゅっ": "左右",
                 "ウィンク": "左", "ウィンク右": "右"}


class _EyeClosure(NamedTuple):
    vertices: set[int]
    depth: float
    squeeze_depth: float


def _prune_hidden_body_arms(model: pmx.Model, rig: RigBuilder) -> int:
    """Delete the body arm faces hidden by a long jacket.

    The long jacket sleeve is a separate low-poly tube.  The body arm underneath
    is always covered, but if it pokes through at sharp twists it reads as a
    white/skin-coloured flap on the sleeve.  Only cf_m_body faces on the arm
    chain are removed, the material and every vertex stay in place.
    """
    if not any("top_jacket" in m.name for m in model.materials):
        return 0
    cache = [None] * len(model.vertices)

    def arm_t(vi):
        if cache[vi] is not None:
            return cache[vi]
        v = model.vertices[vi]
        weights = {bi: w for bi, w in v.normalized()}
        for prefix, chain, arm, elbow, wrist in rig.arm_profile_data:
            if sum(w for bi, w in weights.items() if bi in chain) < 0.5:
                continue
            v1 = tuple(elbow[i] - arm[i] for i in range(3))
            w1 = tuple(v.co[i] - arm[i] for i in range(3))
            l1 = sum(x * x for x in v1)
            t1 = max(0.0, min(1.0, sum(w1[i] * v1[i] for i in range(3)) / l1)) if l1 > 1e-12 else 0.0
            q1 = tuple(arm[i] + v1[i] * t1 for i in range(3))
            d1 = sum((v.co[i] - q1[i]) ** 2 for i in range(3))
            v2 = tuple(wrist[i] - elbow[i] for i in range(3))
            w2 = tuple(v.co[i] - elbow[i] for i in range(3))
            l2 = sum(x * x for x in v2)
            t2 = max(0.0, min(1.0, sum(w2[i] * v2[i] for i in range(3)) / l2)) if l2 > 1e-12 else 0.0
            q2 = tuple(elbow[i] + v2[i] * t2 for i in range(3))
            d2 = sum((v.co[i] - q2[i]) ** 2 for i in range(3))
            cache[vi] = (t1 if d1 <= d2 else 1.0 + t2, True)
            return cache[vi]
        cache[vi] = (0.0, False)
        return cache[vi]

    ranges = []
    pos = 0
    for mat in model.materials:
        n = mat.face_count // 3
        ranges.append((mat.name, pos, n))
        pos += n

    # Only prune when the jacket actually reaches the forearm.
    long_sleeve = False
    for name, start, count in ranges:
        if "top_jacket" not in name:
            continue
        for fi in range(start, start + count):
            for vi in model.faces[fi]:
                t, ok = arm_t(vi)
                if ok and t > 1.6:
                    long_sleeve = True
                    break
            if long_sleeve:
                break
        if long_sleeve:
            break
    if not long_sleeve:
        return 0

    delete = set()
    for name, start, count in ranges:
        if not name.startswith("cf_m_body"):
            continue
        for fi in range(start, start + count):
            hidden = True
            for vi in model.faces[fi]:
                t, ok = arm_t(vi)
                if not ok or t >= 1.90:
                    hidden = False
                    break
            if hidden:
                delete.add(fi)
    if not delete:
        return 0

    kept = []
    counts = []
    for name, start, count in ranges:
        kept_count = 0
        for fi in range(start, start + count):
            if fi in delete:
                continue
            kept.append(model.faces[fi])
            kept_count += 1
        counts.append(kept_count)
    model.faces = kept
    for mat, kept_count in zip(model.materials, counts):
        mat.face_count = kept_count * 3
    return len(delete)


# (MMD morph, MMD panel, source groups, source suffix, English label)
MORPHS = [
    ("まばたき", 2, EYE_GROUPS, "def_cl", "Blink"),
    ("笑い", 2, EYE_GROUPS, "egao_cl", "Smile"),
    ("ウィンク", 2, EYE_GROUPS, "winkl_op", "Wink"),
    ("ウィンク右", 2, EYE_GROUPS, "winkr_op", "Wink R"),
    ("ぎゅっ", 2, EYE_GROUPS, "gyu_cl", "Squeeze"),
    ("悲しい", 2, EYE_GROUPS, "kanasi_op", "Sad"),
    ("じと目", 2, EYE_GROUPS, "ikari_op", "Stare"),
    ("にこり", 2, EYE_GROUPS, "egao_op", "Smiling Eyes"),
    ("あ", 3, MOUTH_GROUPS, "a_l_op", "A"),
    ("い", 3, MOUTH_GROUPS, "i_l_op", "I"),
    ("う", 3, MOUTH_GROUPS, "u_l_op", "U"),
    ("え", 3, MOUTH_GROUPS, "e_l_op", "E"),
    ("お", 3, MOUTH_GROUPS, "o_l_op", "O"),
    ("ん", 3, MOUTH_GROUPS, "n_l_cl", "N"),
    ("にやり", 3, MOUTH_GROUPS, "niko_cl", "Grin"),
    ("にっこり", 3, MOUTH_GROUPS, "egao_op", "Smile"),
    ("ω", 3, MOUTH_GROUPS, "neko_cl", "Omega"),
    ("▲", 3, MOUTH_GROUPS, "san_op", "Triangle"),
    ("どや", 3, MOUTH_GROUPS, "doya_cl", "Proud"),
    ("ちゅ", 3, MOUTH_GROUPS, "kisu_op", "Kiss"),
    ("への字", 3, MOUTH_GROUPS, "ikari_cl", "Frown"),
    ("口開け", 3, MOUTH_GROUPS, "def_op", "Open Mouth"),
    ("怒り", 1, BROW_GROUPS, "oko_op", "Angry"),
    ("困る", 1, BROW_GROUPS, "koma_op", "Troubled"),
    ("上", 1, BROW_GROUPS, "odoro_op", "Brow Up"),
    ("下", 1, BROW_GROUPS, "rakutan_op", "Brow Down"),
    ("不安", 1, BROW_GROUPS, "huan_op", "Uneasy"),
    ("得意", 1, BROW_GROUPS, "doya_op", "Proud Brow"),
    ("真面目", 1, BROW_GROUPS, "sinken_op", "Serious"),
]

# Koikatsu keeps lips, teeth and tongue in separate groups.  Most expressions
# use the same suffix in every group, but a few vowel shapes intentionally use
# a different teeth/tongue variant:
#   i_l_op (large open lips)  -> kuti_ha i_l_cl  (teeth closed / jaw closed)
#   e_l_op (large open lips)  -> kuti_ha / kuti_sita e_s_op (the only e variant)
# Without these aliases the MMD "い"/"え" vertex morphs move the lips but leave
# the 242/246 teeth and tongue vertices behind.
MOUTH_SUFFIX_ALIASES = {
    "i_l_op": {"kuti_ha": ("i_l_cl",)},
    "e_l_op": {"kuti_ha": ("e_s_op",), "kuti_sita": ("e_s_op",)},
}

# The source teeth mesh has separate upper and lower shells.  The reference
# MMD model (and ordinary MMD mouth shapes) only show the upper row for open
# vowels, while う/お/▲ are closed or toothless.  The KKBP base mouth has no
# painted oral cover in front of the lower row, so leaving the lower shell at
# rest makes every open mouth look like a block of teeth.  Hide the lower row
# in every mouth morph and additionally hide the upper row for toothless shapes.
# These names are the MMD morph names in MORPHS (panel == 3).
HIDE_UPPER_TEETH = {"う", "お", "▲"}

# The reference model's い is a thin, nearly closed mouth (max lip movement
# about 1/3 of KKBP's large i_l_op).  Leaving the source amplitude at 1.0
# makes the mouth corner stretch and exposes the oral bag, which reads as a
# torn face in Blender.  Scale only this morph's face motion; the tooth-hide
# offsets below are applied afterwards and stay at full strength.
MOUTH_AMPLITUDE = {"い": 0.30}

# The bones every VMD model is expected to expose.  This intentionally mirrors
# the "MMD standard" names rather than KKBP's internal cf_j_* names.
REQUIRED_STANDARD = {
    "全ての親", "センター", "グルーブ", "腰", "上半身", "上半身2", "下半身",
    "首", "頭", "両目", "左目", "右目",
    "左肩", "左腕", "左ひじ", "左手首", "左手先", "右肩", "右腕", "右ひじ", "右手首", "右手先",
    "左足", "左ひざ", "左足首", "左つま先", "右足", "右ひざ", "右足首", "右つま先",
    "左足ＩＫ", "左つま先ＩＫ", "右足ＩＫ", "右つま先ＩＫ",
}
for _prefix in ("左", "右"):
    for _kind in FINGER_BASE:
        jp, start = FINGER_BASE[_kind]
        for _i in range(3):
            REQUIRED_STANDARD.add(f"{_prefix}{jp}{'０１２３'[int(start) + _i]}")


def find_outfit(source: Path, outfit: int | None = None) -> Path:
    """Find the requested Outfit NN folder (or the first numeric one)."""
    candidates = []
    for p in source.glob("Outfit *"):
        if not p.is_dir() or not (p / "model.pmx").is_file():
            continue
        m = re.match(r"Outfit\s+(\d+)$", p.name, re.I)
        if m:
            candidates.append((int(m.group(1)), p))
    if not candidates:
        raise ValueError("未找到 Outfit NN/model.pmx。请确认选择的是 KKBP 角色根目录。")
    candidates.sort(key=lambda x: x[0])
    if outfit is None or outfit < 0:
        return candidates[0][1]
    for number, p in candidates:
        if number == outfit:
            return p
    raise ValueError(f"导出目录中没有 Outfit {outfit:02d}，可用: " +
                     ", ".join(f"{n:02d}" for n, _ in candidates))


def _morph_parts(name: str):
    if "." not in name:
        return None, None
    group, rest = name.split(".", 1)
    suffix = rest.split("_", 1)[1] if "_" in rest else rest
    return group, suffix


def _vec_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vec_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vec_mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _solve_linear4(matrix, rhs):
    """Solve a 4x4 system with partial pivoting (used for eye sphere fits)."""
    a = [list(matrix[i]) + [rhs[i]] for i in range(4)]
    for col in range(4):
        pivot = max(range(col, 4), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
        div = a[col][col]
        for j in range(col, 5):
            a[col][j] /= div
        for r in range(4):
            if r == col:
                continue
            factor = a[r][col]
            if abs(factor) < 1e-12:
                continue
            for j in range(col, 5):
                a[r][j] -= factor * a[col][j]
    return [a[i][4] for i in range(4)]


def _fit_sphere(points):
    """Least-squares sphere fit for a slightly incomplete eye-white shell."""
    if len(points) < 8:
        return None
    ata = [[0.0] * 4 for _ in range(4)]
    atb = [0.0] * 4
    for x, y, z in points:
        row = (2.0 * x, 2.0 * y, 2.0 * z, 1.0)
        rhs = x * x + y * y + z * z
        for i in range(4):
            atb[i] += row[i] * rhs
            for j in range(4):
                ata[i][j] += row[i] * row[j]
    sol = _solve_linear4(ata, atb)
    if sol is None:
        return None
    cx, cy, cz, k = sol
    r2 = k + cx * cx + cy * cy + cz * cz
    if r2 <= 0.0 or not math.isfinite(r2):
        return None
    r = math.sqrt(r2)
    if r < 1e-4:
        return None
    return (cx, cy, cz), r


class TextureStore:
    """Resolve a material's PNG from the KKBP export and copy it into the PMX."""

    def __init__(self, destination: Path, source_root: Path, outfit: Path, outfit_number: int,
                 apply_masks: bool = True):
        self.destination = destination
        self.tex_dir = destination / "tex"
        self.tex_dir.mkdir(parents=True, exist_ok=False)
        self.cache: dict[str, int] = {}
        self.files: list[str] = []
        self.warnings: list[str] = []
        self._dir_cache = {}
        self.source_root = source_root
        self.outfit = outfit
        self.outfit_number = outfit_number
        self.masked: list[str] = []
        self.apply_masks = bool(apply_masks)
        self.process_masks = bpy_available()

    def _entries(self, directory: Path):
        key = str(directory)
        if key not in self._dir_cache:
            data = {}
            try:
                for p in directory.iterdir():
                    if p.is_file():
                        data.setdefault(p.name.lower(), p)
            except OSError:
                pass
            self._dir_cache[key] = data
        return self._dir_cache[key]

    def resolve(self, material: str, folder: Path) -> int:
        dirs = [
            folder / "pre_light", folder / "Pre_light",
            folder / "pre_dark", folder / "Pre_dark",
            folder,
        ]
        candidates = [
            material + "_light.png", material + ".png", material + "_dark.png",
            material + "_MT_CT.png", material + "_MT.png", material + "_CM.png",
        ]
        chosen = None
        for directory in dirs:
            entries = self._entries(directory)
            for candidate in candidates:
                p = entries.get(candidate.lower())
                if p is not None:
                    chosen = p
                    break
            if chosen:
                break
        if chosen is None:
            self.warnings.append(f"未找到贴图: {material}")
            return -1

        key = str(chosen.resolve())
        if key in self.cache:
            return self.cache[key]
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", material).strip("_")[:80] or "tex"
        dest_name = f"{len(self.files):03d}_{safe}{chosen.suffix.lower() or '.png'}"
        dest = self.tex_dir / dest_name
        masks: list[Path] = []
        if self.apply_masks:
            if material == "cf_m_body":
                # The game uses the outfit-specific coverage mask for the
                # shared body texture.  Fall back to the generic mask for
                # older exports.  Disabling this switch keeps the complete
                # pre_light body texture instead of cutting holes where
                # clothing covers it.
                for candidate in (self.source_root / f"cf_m_body_AM_{self.outfit_number:02d}.png",
                                  self.source_root / "cf_m_body_AM.png"):
                    if candidate.is_file():
                        masks = [candidate]
                        break
            else:
                m = folder / (material + "_AM.png")
                if m.is_file():
                    masks = [m]
        used_mask = (apply_alpha_mask(chosen, dest, masks)
                     if self.process_masks and masks else False)
        if not used_mask:
            if not self.process_masks and masks:
                self.warnings.append(f"未在 Blender 内运行，未应用透明遮罩: {material}")
            shutil.copyfile(chosen, dest) if not dest.exists() else None
        else:
            self.masked.append(material)
        self.cache[key] = len(self.files)
        self.files.append("tex/" + dest_name)
        return self.cache[key]


class Converter:
    def __init__(self, source: Path, destination: Path, outfit: int | None = -1,
                 a_pose: float = 37.5, scale: float = 12.5, eye_default: bool = False,
                 apply_masks: bool = True, face_shape: bool = True,
                 preserve_extras: bool = True):
        self.source = source.resolve()
        self.destination = destination.resolve()
        self.outfit_number = outfit
        self.a_pose = float(a_pose)
        self.scale = float(scale)
        self.eye_default = bool(eye_default)
        self.apply_masks = bool(apply_masks)
        self.face_shape = bool(face_shape)
        self.preserve_extras = bool(preserve_extras)
        self.warnings: list[str] = []
        self.report: dict = {}
        self.eye_fix_report: dict = {}
        self.eye_default_report: dict = {}
        self.skin_color = (1.0, 1.0, 1.0)
        self.eyebrow_color = None

    @staticmethod
    def _custom_value(path, key):
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            return None
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict) and item.get("Name") == key:
                return item.get("Value")
        return None

    @staticmethod
    def _parse_color(value):
        if not isinstance(value, str):
            return None
        match = re.search(r"RGBA\(([^)]+)\)", value)
        if not match:
            return None
        try:
            parts = [float(x) for x in match.group(1).split(",")]
        except ValueError:
            return None
        if len(parts) < 3:
            return None
        return tuple(max(0.0, min(1.0, x)) for x in parts[:3])

    def _load_character_tones(self):
        skin_main = self._parse_color(self._custom_value(
            self.source / "KK_ChaFileCustomBody.json", "skinMainColor"))
        skin_sub = self._parse_color(self._custom_value(
            self.source / "KK_ChaFileCustomBody.json", "skinSubColor"))
        if skin_main and skin_sub:
            # The game skin shader blends main/sub by lighting.  MMD has a
            # single diffuse multiplier, so use the midpoint instead of the
            # nearly white main tone.
            self.skin_color = tuple((a + b) * 0.5 for a, b in zip(skin_main, skin_sub))
        elif skin_main:
            self.skin_color = skin_main
        eyebrow = self._parse_color(self._custom_value(
            self.source / "KK_ChaFileCustomFace.json", "eyebrowColor"))
        self.eyebrow_color = eyebrow

    def _load_bone_scales(self) -> dict:
        """Read KKBP's final bone scale table (accessory-root scale is not in PMX)."""
        for filename in ("KK_FinalBoneInfo.json", "KK_EditBoneInfo.json"):
            path = self.source / filename
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                continue
            scales = {}
            for entry in data if isinstance(data, list) else []:
                name = entry.get("boneName")
                scale = entry.get("scale")
                if name and isinstance(scale, (list, tuple)) and len(scale) == 3:
                    scales[name] = tuple(float(x) for x in scale)
            return scales
        return {}

    def _load_edit_info(self) -> dict:
        """Read KKBP's EditBoneInfo rest-pose world matrices."""
        for filename in ("KK_EditBoneInfo.json",):
            path = self.source / filename
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                continue
            info = {}
            for entry in data if isinstance(data, list) else []:
                name = entry.get("boneName")
                world = entry.get("worldTransform")
                if name and isinstance(world, (list, tuple)) and len(world) == 16:
                    info[name] = tuple(float(x) for x in world)
            return info
        return {}

    def _load_bone_info(self) -> dict:
        """Read final world rotations/scales needed to restore face shape."""
        for filename in ("KK_FinalBoneInfo.json", "KK_EditBoneInfo.json"):
            path = self.source / filename
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                continue
            info = {}
            for entry in data if isinstance(data, list) else []:
                name = entry.get("boneName")
                world_scale = entry.get("worldScale")
                world_rotation = entry.get("worldRotation")
                if not name:
                    continue
                world_position = entry.get("worldPosition")
                if isinstance(world_scale, (list, tuple)) and len(world_scale) == 3:
                    info[name] = {
                        "worldScale": tuple(float(x) for x in world_scale),
                        "worldRotation": tuple(float(x) for x in world_rotation)
                        if isinstance(world_rotation, (list, tuple)) and len(world_rotation) == 4
                        else None,
                        "worldPosition": tuple(float(x) for x in world_position)
                        if isinstance(world_position, (list, tuple)) and len(world_position) == 3
                        else None,
                    }
            return info
        return {}

    def run(self):
        self.report = {}
        source = self.source
        if not (source / "model.pmx").is_file():
            raise ValueError("所选目录中没有 model.pmx，请选择 KKBP 导出的角色根目录。")
        cfg_path = source / "KK_KKBPExporterConfig.json"
        self.exporter_version = None
        if cfg_path.is_file():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                self.exporter_version = cfg.get("exporterVersion")
                if cfg.get("exportWithEnabledShapekeys") or cfg.get("exportCurrentPose"):
                    raise ValueError("导出时请关闭 Freeze Shapekeys 与 Freeze Current Pose，再重新从游戏导出。")
            except json.JSONDecodeError:
                self.warnings.append("KK_KKBPExporterConfig.json 不是有效 JSON，已忽略。")
        outfit_dir = find_outfit(source, self.outfit_number)
        base = pmx.load(source / "model.pmx")
        outfit = pmx.load(outfit_dir / "model.pmx")
        self._check_compatible(base, outfit)
        if not base.bones:
            raise ValueError("源 PMX 没有骨骼。")
        if not base.vertices or not base.faces:
            raise ValueError("源 PMX 没有网格。")

        # Validate the actual serialized PMX and textures before exposing a
        # result folder. An interrupted export must not look like a success.
        self.destination.parent.mkdir(parents=True, exist_ok=True)
        if self.destination.exists():
            raise FileExistsError(f"输出目录已存在: {self.destination}")
        with tempfile.TemporaryDirectory(prefix=".kktommd-", dir=self.destination.parent) as tmp:
            staging = Path(tmp) / "output"
            staging.mkdir()
            report = self._convert(base, outfit, outfit_dir, staging)
            if self.destination.exists():
                raise FileExistsError(f"输出目录已存在: {self.destination}")
            staging.rename(self.destination)
        self.report = report
        return self.destination / "model.pmx", report

    def _convert(self, base, outfit, outfit_dir: Path, staging: Path):
        source = self.source
        rig = RigBuilder(base, outfit, self.a_pose, self.scale,
                         bone_scales=self._load_bone_scales(),
                         face_shape=self.face_shape,
                         bone_info=self._load_bone_info(),
                         edit_bone_info=self._load_edit_info(),
                         preserve_extras=self.preserve_extras)
        missing = rig.missing_required()
        if missing:
            raise ValueError("骨骼映射缺少必要骨骼: " + ", ".join(missing))

        final = pmx.Model()
        final.name = re.sub(r"^\d{8,}_", "", source.name) or "Koikatsu"
        final.name_en = "Koikatsu"
        final.comment = (f"Koikatsu -> MMD PMX via KKtoMMD Bridge; outfit {outfit_dir.name}; "
                         f"A-pose {self.a_pose:g} deg; scale {self.scale:g}")
        final.comment_en = "Generated by KKtoMMD Bridge"

        # Vertex arrays.  Base vertices stay at indices 0..n-1, so the base
        # facial morph offsets remain valid without remapping.
        base_count = len(base.vertices)
        final.vertices = [rig.final_vertex(v) for v in base.vertices]
        final.vertices.extend(rig.final_vertex(v) for v in outfit.vertices)
        self._load_character_tones()

        store = TextureStore(staging, source, outfit_dir,
                             int(re.match(r"Outfit\s+(\d+)", outfit_dir.name, re.I).group(1)),
                             apply_masks=self.apply_masks)
        self._add_geometry(final, base, 0, source, store)
        self._add_geometry(final, outfit, base_count, outfit_dir, store)
        self._apply_character_tones(final)
        # Never delete cf_m_body arm faces.  Transparency/coverage is handled
        # by the AM mask texture and the "应用透明遮罩" switch; the base body
        # itself must remain a complete mesh in every mode.
        pruned_body_faces = 0
        self._add_morphs(final, base, rig, final.vertices)
        final.bones = rig.bones
        eye_depths = self._fix_eye_geometry(final, base)
        self._apply_game_default_eyes(final)
        self._add_eye_closure_depth(final, eye_depths)
        final.display = self._build_display(final)
        final.textures = store.files
        self.warnings.extend(store.warnings)

        if not final.faces or not final.materials:
            raise ValueError("转换后没有可用网格/材质。")
        self._check_material_face_counts(final)
        if any(not (staging / t).is_file() for t in final.textures):
            raise ValueError("贴图复制后校验失败。")

        out_path = staging / "model.pmx"
        pmx.save(out_path, final)
        reloaded = pmx.load(out_path)
        report = validate(reloaded, staging)
        empty_twists = [name for name, count in report["twist_weighted_vertices"].items()
                        if count == 0]
        if empty_twists:
            self.warnings.append("以下手臂捩骨没有直接绑定的顶点：" + "、".join(empty_twists))
        report.update(rig.summary())
        report.update({
            "accessory_hair_bones": len(getattr(rig, "accessory_hair_names", ())),
            "preserved_extra_bones": sorted(getattr(rig, "extra_selected_names", ())),
            "preserve_extras": self.preserve_extras,
            "accessory_hair_scale_roots": list(getattr(rig, "accessory_hair_scale_roots", ())),
            "face_shape_enabled": self.face_shape,
            "face_shape_bones": list(getattr(rig, "head_face_scale_bones", ())),
            "face_shape_scaled_vertices": int(getattr(rig, "head_face_scaled_vertices", 0)),
            "skin_color": list(self.skin_color),
            "eyebrow_color": list(self.eyebrow_color) if self.eyebrow_color else None,
            "source": str(source),
            "exporter_version": self.exporter_version,
            "append_rotation_bones": sum(1 for b in reloaded.bones if b.has_additional_rotate),
            "twist_helper_bones": [b.name for b in reloaded.bones
                                    if "捩" in b.name and b.name[-1] in "123"],
            "outfit": outfit_dir.name,
            "outfit_number": int(re.match(r"Outfit\s+(\d+)", outfit_dir.name, re.I).group(1)),
            "model_name": final.name,
            "source_vertices": len(base.vertices) + len(outfit.vertices),
            "source_faces": len(base.faces) + len(outfit.faces),
            "warnings": self.warnings,
            "morphs": [m.name for m in reloaded.morphs],
            "textures_copied": len(final.textures),
            "alpha_masks_enabled": self.apply_masks,
            "textures_with_alpha_masks": store.masked,
            "hidden_body_arm_faces_removed": pruned_body_faces,
            "texture_folder": "tex",
            "eye_geometry": self.eye_fix_report,
            "game_default_eyes": self.eye_default_report,
            "format": "PMX 2.0 / UTF-16LE",
        })
        (staging / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    # ------------------------------------------------------------------
    @staticmethod
    def _check_compatible(base, outfit):
        if len(base.bones) != len(outfit.bones):
            raise ValueError("本模型与服装的骨骼数量不同；请确认服装文件来自同一次 KKBP 导出。")
        for a, b in zip(base.bones, outfit.bones):
            if a.name != b.name or a.parent != b.parent:
                raise ValueError("本模型与服装的骨骼名称/层级不同；请重新从游戏一次导出。")

    def _add_geometry(self, final, model, offset, folder, store):
        cursor = 0
        for sm in model.materials:
            count = int(sm.face_count)
            if count < 0 or count % 3:
                raise ValueError(f"材质 {sm.name} 的索引数量异常: {count}")
            n_faces = count // 3
            faces = model.faces[cursor:cursor + n_faces]
            cursor += n_faces
            if not faces or count == 0 or HIDDEN_MATERIAL.search(sm.name):
                continue
            low = sm.name.lower()
            # Some KA hair-front materials (Asuna: cf_m_hair_f_ryl_002_00)
            # have a dark/transparent pre_light texture.  The game uses the
            # material's diffuse plus shader masks, so using that pre_light as
            # an MMD base texture makes the whole fringe transparent.  Use the
            # source diffuse color without the alpha card for those materials.
            ryl_hair = "hair" in low and "ryl" in low
            tex = -1 if ryl_hair else store.resolve(sm.name, folder)
            mat = self._make_material(sm, tex)
            if ryl_hair:
                mat.diffuse = tuple(sm.diffuse)
                mat.edge = False
            mat.face_count = count
            final.materials.append(mat)
            for a, b, c in faces:
                final.faces.append((offset + a, offset + b, offset + c))
        if cursor != len(model.faces):
            raise ValueError(f"材质面数与模型面数不一致 ({cursor} != {len(model.faces)})")

    def _apply_character_tones(self, final):
        """Apply the card's skin/eyebrow tones to the skin materials."""
        for mat in final.materials:
            name = mat.name.lower()
            if name == "cf_m_face_00" or name.startswith("cf_m_body"):
                r, g, b = self.skin_color
                mat.diffuse = (r, g, b, mat.diffuse[3] if len(mat.diffuse) > 3 else 1.0)
            elif name == "cf_m_mayuge_00" and self.eyebrow_color:
                r, g, b = self.eyebrow_color
                mat.diffuse = (r, g, b, mat.diffuse[3] if len(mat.diffuse) > 3 else 1.0)

    @staticmethod
    def _make_material(src, texture):
        m = pmx.Material()
        m.name = src.name
        m.name_en = src.name_en or src.name
        low = src.name.lower()
        # Keep every material at MMD's neutral defaults so the model is not
        # darkened/grayed by the exporter.  This is the same 1/1/1 diffuse,
        # 0/0/0 specular and 0.5/0.5/0.5 ambient shown in MMD's material panel.
        m.diffuse = (1.0, 1.0, 1.0, 1.0)
        m.ambient = (0.5, 0.5, 0.5)
        m.specular = (0.0, 0.0, 0.0)
        m.shininess = 5.0
        m.double_sided = True
        m.drop_shadow = not any(t in low for t in ("eyeline", "hitomi", "sirome", "namida"))
        m.self_shadow_map = m.drop_shadow
        m.self_shadow = m.drop_shadow
        m.edge = not any(t in low for t in NO_EDGE) and "hair" not in low
        m.edge_color = (0.20, 0.14, 0.14, 1.0)
        m.edge_size = 0.32
        m.texture = texture
        m.sphere_texture = -1
        m.sphere_mode = 0
        m.shared_toon = True
        m.toon_texture = 0
        m.comment = src.comment or ""
        return m

    def _default_eye_blink_fraction(self) -> float:
        """Read the eye open/close blend of Koikatsu's 'デフォルト' pattern.

        Koikatsu's neutral face is not the raw eye-open mesh: its eye face,
        eye white, eyelid lines and related shapes use 19% of the closed shape
        and 81% of the open shape.  KKBP exports the base mesh at 100% open, so
        the PMX initial face looks too wide unless that 19% default is baked
        in.  Read the actual pattern instead of hard-coding it so custom
        exports remain correct.
        """
        path = self.source / "KK_BlendShapeInfo.json"
        if not path.is_file():
            return 0.0
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            return 0.0
        for pattern in data if isinstance(data, list) else []:
            if pattern.get("patternName") != "デフォルト":
                continue
            values = []
            names = pattern.get("blendShapeName", [])
            weights = pattern.get("blendShapeWeight", [])
            for name, weight in zip(names, weights):
                group, suffix = _morph_parts(name)
                if group in EYE_GROUPS and suffix == "def_cl":
                    values.append(float(weight))
            if values:
                return max(0.0, min(1.0, sum(values) / len(values) / 100.0))
        return 0.0

    def _apply_game_default_eyes(self, final):
        """Bake the game's neutral blink into the base and compensate morphs.

        Subtract the base shift on the lids controlled by each expression.
        A wink leaves the other lid at its neutral opening, so overlapping
        left and right wink tracks can close either eye independently.
        """
        blink = next((m for m in final.morphs if m.name == "まばたき"), None)
        fraction = self._default_eye_blink_fraction() if self.eye_default else 0.0
        self.eye_default_report = {
            "enabled": self.eye_default,
            "blink_fraction": round(fraction, 5),
            "applied": False,
            "compensated_vertices": 0,
            "compensated_morphs": 0,
        }
        if blink is None or fraction <= 1e-6:
            return
        shift = {}
        for off in blink.offsets:
            d = _vec_mul(tuple(off.offset), fraction)
            if max(abs(x) for x in d) > 1e-9:
                shift[off.index] = d
        if not shift:
            return
        # Partition before moving the vertices. Both winks used to subtract
        # the whole blink, reopening one lid when the two tracks overlapped.
        eye_x = {b.name: b.position[0] for b in final.bones if b.name in ("左目", "右目")}
        wink_shifts = {}
        if len(eye_x) == 2 and eye_x["左目"] != eye_x["右目"]:
            middle = (eye_x["左目"] + eye_x["右目"]) * 0.5
            for name, sides in _CLOSING_EYES.items():
                if len(sides) == 1:
                    direction = eye_x[sides + "目"] - middle
                    wink_shifts[name] = {
                        i: delta for i, delta in shift.items()
                        if (final.vertices[i].co[0] - middle) * direction > 0
                    }
        for index, d in shift.items():
            p = final.vertices[index].co
            final.vertices[index].co = _vec_add(tuple(p), d)
        compensated_morphs = 0
        for mo in final.morphs:
            changed = False
            offsets = {off.index: tuple(off.offset) for off in mo.offsets}
            # Compensate all affected vertices of an eye expression, even
            # those without an explicit offset in the original morph.
            compensation = wink_shifts.get(mo.name, shift)
            indices = set(offsets) | (set(compensation) if mo.category == 2 else set())
            kept = []
            for index in sorted(indices):
                d = offsets.get(index, (0.0, 0.0, 0.0))
                if index in compensation:
                    d = _vec_sub(d, compensation[index])
                    changed = True
                if max(abs(x) for x in d) >= 1e-7:
                    kept.append(pmx.VertexMorphOffset(index, d))
            if changed:
                compensated_morphs += 1
                mo.offsets = kept
        self.eye_default_report.update({
            "applied": True,
            "compensated_vertices": len(shift),
            "compensated_morphs": compensated_morphs,
        })

    def _fix_eye_geometry(self, final, base) -> dict[str, _EyeClosure]:
        """Use the eyeball centre as pivot but leave the white on the head.

        KKBP's hitomi material is the iris/pupil overlay; the eye white is a
        separate spherical shell.  The eye bone must rotate only the iris,
        otherwise a large gaze turns the whole eyeball and the eyelids expose
        the white's cut edge.  The white stays weighted to 頭; only the fitted
        eyeball centre is used as the 左目/右目 pivot so the iris rotates in
        place without moving the white. Return per-eye closing offsets for
        use after the optional neutral blink has been baked.
        """
        closing_depths = {}
        white: set[int] = set()
        hitomi: set[int] = set()
        cursor = 0
        for mat in base.materials:
            n = int(mat.face_count) // 3
            faces = base.faces[cursor:cursor + n]
            if "sirome" in mat.name.lower():
                for f in faces:
                    white.update(f)
            if "hitomi" in mat.name.lower():
                for f in faces:
                    hitomi.update(f)
            cursor += n
        if not white or not hitomi:
            return closing_depths
        bones = {b.name: i for i, b in enumerate(final.bones)}
        if "左目" not in bones or "右目" not in bones:
            return closing_depths
        head_bone = bones.get("頭")
        left_sign = 1.0 if final.bones[bones["左目"]].position[0] >= 0 else -1.0
        for side, bone_name in (("左", "左目"), ("右", "右目")):
            sign = left_sign if side == "左" else -left_sign
            whites = [i for i in white if final.vertices[i].co[0] * sign > 0]
            hids = [i for i in hitomi if final.vertices[i].co[0] * sign > 0]
            if len(whites) < 8 or not hids:
                continue
            fit = _fit_sphere([final.vertices[i].co for i in whites])
            if fit is None:
                continue
            center, radius = fit
            eye_bone = bones[bone_name]
            # The KKBP hitomi overlay is nearly flat and some of its rim is
            # inside the white shell.  With the white now fixed on the head,
            # that rim would disappear behind the sclera at large gaze angles.
            # Clamp only the inside vertices to the white surface; the pupil
            # centre (already outside the sphere) keeps its original rest
            # position and the iris rotates around the fitted eyeball centre.
            margin = 0.006 * self.scale / 12.5
            max_lift = 0.0
            for i in hids:
                v = final.vertices[i]
                dx = v.co[0] - center[0]
                dy = v.co[1] - center[1]
                dz = v.co[2] - center[2]
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if 1e-9 < dist < radius + margin:
                    max_lift = max(max_lift, radius + margin - dist)
                    scale = (radius + margin) / dist
                    v.co = (center[0] + dx * scale, center[1] + dy * scale,
                            center[2] + dz * scale)
            # Guard against any source mapping that accidentally put the
            # white on an eye bone: move that influence back to the head.
            if head_bone is not None:
                for i in whites:
                    v = final.vertices[i]
                    pairs = {bi: w for bi, w in v.normalized() if bi == eye_bone}
                    if not pairs:
                        continue
                    kept = [(bi, w) for bi, w in v.normalized() if bi != eye_bone]
                    kept.append((head_bone, pairs[eye_bone]))
                    total = sum(w for _, w in kept)
                    if total <= 1e-9:
                        continue
                    v.bones = [bi for bi, _ in kept[:4]]
                    v.weights = [w / total for _, w in kept[:4]]
                    v.weight_type = 0 if len(kept) == 1 else (1 if len(kept) == 2 else 2)
                    if len(v.bones) < 4:
                        v.bones += [0] * (4 - len(v.bones))
                        v.weights += [0.0] * (4 - len(v.weights))
                    v.sdef = None
            final.bones[eye_bone].position = center
            # A rigid retreat in PMX +Z leaves UVs and gaze pivots intact.
            # Reserve a quarter-width for oblique gaze on shallow caps and
            # cover the radial lift on deeply embedded ones. Squeezing the
            # lids can expose the full rim, so allow the whole cap depth.
            iris = [final.vertices[i].co for i in hids]
            width = max(p[0] for p in iris) - min(p[0] for p in iris)
            span = max(p[2] for p in iris) - min(p[2] for p in iris)
            depth = max(width * 0.25, span * 0.75, max_lift * 1.25) + margin
            squeeze_depth = max(depth, span + margin)
            # Keep the two layers together through partial blinks. Even a
            # small difference can hide the iris behind a shallow sclera.
            closing_depths[side] = _EyeClosure(set(whites).union(hids), depth, squeeze_depth)
            self.eye_fix_report[bone_name] = {
                "white_center": [round(float(x), 6) for x in center],
                "white_radius": round(float(radius), 6),
                "white_vertices": len(whites),
                "iris_vertices": len(hids),
                "eye_white_follows_eye": False,
                "eye_white_bone": "頭",
                "iris_surface_clamped": True,
                "closing_depth": round(depth, 6),
                "squeeze_depth": round(squeeze_depth, 6),
            }
        return closing_depths

    @staticmethod
    def _add_eye_closure_depth(final, closing_depths: dict[str, _EyeClosure]):
        """Bake occlusion into direct PMX vertex keys, never into neutral gaze."""
        for morph in final.morphs:
            if morph.type != 1 or morph.name not in _CLOSING_EYES:
                continue
            offsets = {o.index: o.offset for o in morph.offsets}
            for side in _CLOSING_EYES[morph.name]:
                eye = closing_depths.get(side)
                if eye is None:
                    continue
                depth = eye.squeeze_depth if morph.name == "ぎゅっ" else eye.depth
                for i in eye.vertices:
                    x, y, z = offsets.get(i, (0.0, 0.0, 0.0))
                    offsets[i] = (x, y, z + depth)
            morph.offsets = [pmx.VertexMorphOffset(i, d) for i, d in sorted(offsets.items())]

    @staticmethod
    def _add_morphs(final, base, rig, final_vertices):
        groups = defaultdict(lambda: defaultdict(list))
        for mo in base.morphs:
            if mo.type != 1:
                continue
            group, suffix = _morph_parts(mo.name)
            if group and suffix:
                groups[group][suffix].append(mo)

        def add_offsets(offsets, morph):
            for off in morph.offsets:
                if not (0 <= off.index < len(base.vertices)):
                    continue
                pairs = base.vertices[off.index].normalized()
                delta = rig.apply_offset(pairs, tuple(off.offset))
                if max(abs(x) for x in delta) < 1e-9:
                    continue
                delta = _vec_mul(delta, rig.scale)
                old = offsets.get(off.index)
                offsets[off.index] = delta if old is None else _vec_add(old, delta)

        # Connected components of the source tooth material = upper/lower shells.
        tooth_faces = []
        cursor = 0
        for mat in base.materials:
            n = mat.face_count // 3
            if mat.name == "cf_m_tooth":
                tooth_faces.extend(base.faces[cursor:cursor + n])
            cursor += n
        tooth_adj = defaultdict(set)
        for a, b, c in tooth_faces:
            tooth_adj[a].update((b, c))
            tooth_adj[b].update((a, c))
            tooth_adj[c].update((a, b))
        tooth_comps = []
        seen = set()
        for v in tooth_adj:
            if v in seen:
                continue
            q = [v]
            seen.add(v)
            comp = []
            while q:
                x = q.pop()
                comp.append(x)
                for y in tooth_adj[x]:
                    if y not in seen:
                        seen.add(y)
                        q.append(y)
            tooth_comps.append(comp)
        # Upper shell has the larger average Y (PMX is Y-up).
        tooth_comps.sort(key=lambda c: sum(final_vertices[i].co[1] for i in c) / len(c))
        lower_teeth = set(tooth_comps[0]) if tooth_comps else set()
        upper_teeth = set(tooth_comps[-1]) if len(tooth_comps) > 1 else set()
        lower_center = tuple(
            sum(final_vertices[i].co[k] for i in lower_teeth) / max(1, len(lower_teeth))
            for k in range(3)
        )
        upper_center = tuple(
            sum(final_vertices[i].co[k] for i in upper_teeth) / max(1, len(upper_teeth))
            for k in range(3)
        )
        # Pull hidden teeth well behind the mouth surface.  Collapsing them at
        # their original depth would still show shrunken teeth at half morph
        # values; moving the collapse point behind the oral cavity means they
        # disappear early, as they do in the reference model.
        hide_back = 0.08 * rig.scale
        lower_center = (lower_center[0], lower_center[1], lower_center[2] + hide_back)
        upper_center = (upper_center[0], upper_center[1], upper_center[2] + hide_back)

        for mmd_name, panel, group_names, suffix, english in MORPHS:
            offsets = {}
            for group in group_names:
                suffixes = [suffix]
                if group in MOUTH_GROUPS and suffix in MOUTH_SUFFIX_ALIASES:
                    suffixes.extend(s for s in MOUTH_SUFFIX_ALIASES[suffix].get(group, ())
                                    if s != suffix)
                for source_suffix in suffixes:
                    for mo in groups.get(group, {}).get(source_suffix, []):
                        add_offsets(offsets, mo)
            amplitude = MOUTH_AMPLITUDE.get(mmd_name)
            if amplitude is not None:
                offsets = {i: _vec_mul(d, amplitude) for i, d in offsets.items()}
            if panel == 3:
                # Collapse the lower tooth shell inside the mouth for every
                # mouth shape.  The お/う/▲ shapes also lose the upper row.
                for i in lower_teeth:
                    p = final_vertices[i].co
                    offsets[i] = (lower_center[0] - p[0], lower_center[1] - p[1],
                                  lower_center[2] - p[2])
                if mmd_name in HIDE_UPPER_TEETH:
                    for i in upper_teeth:
                        p = final_vertices[i].co
                        offsets[i] = (upper_center[0] - p[0], upper_center[1] - p[1],
                                      upper_center[2] - p[2])
            if not offsets:
                continue
            mo = pmx.Morph()
            mo.name = mmd_name
            mo.name_en = english
            mo.category = panel
            mo.type = 1
            for index in sorted(offsets):
                d = offsets[index]
                if max(abs(x) for x in d) < 1e-7:
                    continue
                mo.offsets.append(pmx.VertexMorphOffset(index, d))
            if mo.offsets:
                final.morphs.append(mo)

    @staticmethod
    def _check_material_face_counts(final):
        total = sum(m.face_count for m in final.materials)
        if total != len(final.faces) * 3:
            raise ValueError("最终材质索引总数与面数不一致。")

    @staticmethod
    def _build_display(final):
        bones = {b.name: i for i, b in enumerate(final.bones)}
        def frame(name, items, special=False):
            d = pmx.DisplayItem()
            d.name = name
            d.name_en = name
            d.special = special
            d.items = [(k, i) for k, i in items if i >= 0]
            return d

        root = frame("Root", [(0, bones["全ての親"])], True)
        facial = frame("表情", [(1, i) for i in range(len(final.morphs))], True)
        center = frame("センター", [(0, bones[n]) for n in ("センター", "グルーブ", "腰") if n in bones])
        upper = frame("体(上)", [(0, bones[n]) for n in ("上半身", "上半身2", "首", "頭") if n in bones])
        arms = []
        for prefix in ("左", "右"):
            for name in ("肩P", "肩", "肩C", "腕", "腕捩", "腕捩1", "腕捩2", "腕捩3",
                         "ひじ", "手捩", "手捩1", "手捩2", "手捩3", "手首", "手先"):
                n = prefix + name
                if n in bones:
                    arms.append((0, bones[n]))
        arm_frame = frame("腕", arms)
        fingers = []
        for prefix in ("左", "右"):
            for kind in FINGER_BASE:
                for i in range(3):
                    jp, start = FINGER_BASE[kind]
                    n = f"{prefix}{jp}{'０１２３'[int(start) + i]}"
                    if n in bones:
                        fingers.append((0, bones[n]))
        finger_frame = frame("指", fingers)
        lower = frame("体(下)", [(0, bones[n]) for n in ("下半身", "腰キャンセル左", "腰キャンセル右") if n in bones])
        legs = []
        for prefix in ("左", "右"):
            for name in ("足", "ひざ", "足首", "つま先"):
                n = prefix + name
                if n in bones:
                    legs.append((0, bones[n]))
        leg_frame = frame("足", legs)
        ik = []
        for prefix in ("左", "右"):
            for name in ("足IK親", "足ＩＫ", "つま先ＩＫ"):
                n = prefix + name
                if n in bones:
                    ik.append((0, bones[n]))
        ik_frame = frame("ＩＫ", ik)
        other = []
        for n in ("両目", "左目", "右目", "あご", "舌１", "舌２", "舌３"):
            if n in bones:
                other.append((0, bones[n]))
        other_frame = frame("その他", other)
        return [root, facial, center, upper, arm_frame, finger_frame, lower, leg_frame, ik_frame, other_frame]


def validate(model: pmx.Model, folder: Path):
    """Structural checks that catch the usual PMX corruption classes."""
    n = len(model.vertices)
    nb = len(model.bones)
    names = [b.name for b in model.bones]
    if len(set(names)) != nb:
        dup = sorted({x for x in names if names.count(x) > 1})
        raise ValueError("PMX 存在重名骨骼: " + ", ".join(dup[:10]))
    # Hair, skirt, slot-attached ribbons and live clothing roots keep their names.
    # Internal skin/bust/face helpers must still be folded onto the rig.
    leftovers = [n for i, n in enumerate(names)
                 if n.startswith(("cf_", "p_cf_", "ct_"))
                 and not (re.search(r"hair|髪", n, re.I)
                          or n.startswith("cf_j_sk_")
                          or is_accessory_bone(model.bones, i))]
    if leftovers:
        raise ValueError("PMX 仍含 KKBP 内部骨骼: " + ", ".join(leftovers[:10]))
    if not model.vertices or not model.faces:
        raise ValueError("PMX 没有网格")
    for i, b in enumerate(model.bones):
        if b.parent != -1 and not (0 <= b.parent < nb):
            raise ValueError(f"骨骼 {b.name} 的父索引越界")
        if b.parent == i and i != 0:
            raise ValueError(f"骨骼 {b.name} 自引用")
        if b.is_ik:
            if not (0 <= b.ik_target < nb):
                raise ValueError(f"IK 骨骼 {b.name} 的目标越界")
            for link in b.ik_links:
                if not (0 <= link.target < nb):
                    raise ValueError(f"IK 骨骼 {b.name} 的链索引越界")
        if b.has_additional_rotate or b.has_additional_location:
            if b.additional_transform is None or not (0 <= b.additional_transform[0] < nb):
                raise ValueError(f"骨骼 {b.name} 的追加变形目标越界")
        if isinstance(b.display_connection, int):
            if b.display_connection != -1 and not (0 <= b.display_connection < nb):
                raise ValueError(f"骨骼 {b.name} 的表示先索引越界")
        elif not all(math.isfinite(x) for x in b.display_connection):
            raise ValueError(f"骨骼 {b.name} 的表示先含非有限数值")
    for b in model.bones:
        if b.name in ("左足ＩＫ", "右足ＩＫ"):
            targets = [model.bones[x.target].name for x in b.ik_links]
            if "足" not in targets and "ひざ" not in " ".join(targets):
                raise ValueError(f"{b.name} 没有腿部 IK 链")
    # Count actual influences after PMX serialization. A complete skeleton
    # alone cannot detect a regression that folds all twist weights away.
    twist_counts = {side + joint + "捩" + suffix: 0
                    for side in ("左", "右") for joint in ("腕", "手")
                    for suffix in ("", "1", "2", "3")}
    for v in model.vertices:
        if not all(math.isfinite(x) for x in (*v.co, *v.normal, *v.uv)):
            raise ValueError("顶点含非有限数值")
        pairs = v.normalized()
        if not pairs or abs(sum(w for _, w in pairs) - 1.0) > 1e-4:
            raise ValueError("顶点权重未归一化")
        if any(not (0 <= b < nb) for b, _ in pairs):
            raise ValueError("顶点权重引用了不存在的骨骼")
        for b, weight in pairs:
            if weight > 1e-5 and names[b] in twist_counts:
                twist_counts[names[b]] += 1
    for m in model.materials:
        if m.face_count < 0 or m.face_count % 3:
            raise ValueError(f"材质 {m.name} 的面数不是 3 的倍数")
        if m.face_count and m.texture >= len(model.textures):
            raise ValueError(f"材质 {m.name} 的贴图索引越界")
    if sum(m.face_count for m in model.materials) != len(model.faces) * 3:
        raise ValueError("材质索引总数与面数不一致")
    for t in model.textures:
        if not (folder / t).is_file():
            raise ValueError("贴图不存在: " + t)
    for mo in model.morphs:
        for off in mo.offsets:
            if mo.type == 1:
                if not (0 <= off.index < n):
                    raise ValueError(f"形态键 {mo.name} 的顶点索引越界")
                if not all(math.isfinite(x) for x in off.offset):
                    raise ValueError(f"形态键 {mo.name} 含非有限数值")
    missing = sorted(REQUIRED_STANDARD - set(names))
    if missing:
        raise ValueError("缺少 MMD 标准骨骼: " + ", ".join(missing))
    return {
        "format": "PMX 2.0",
        "vertices": n,
        "triangles": len(model.faces),
        "materials": len(model.materials),
        "textures": len(model.textures),
        "bones": nb,
        "ik_bones": sum(1 for b in model.bones if b.is_ik),
        "morphs_count": len(model.morphs),
        "twist_weighted_vertices": twist_counts,
        "standard_bones_present": True,
    }
