"""Build an MMD-standard rig from a KKBP PMX intermediate."""
from __future__ import annotations

import copy
import math
import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field

from . import pmx
from .display_ref import REFERENCE_DISPLAY, REFERENCE_HEAD_Y

# ---------------------------------------------------------------------------
# Source -> MMD bone names
# ---------------------------------------------------------------------------

SOURCE_TO_STANDARD: dict[str, str] = {
    "cf_j_spine01": "上半身",
    # Reference MMD models use 上半身 -> 上半身2 without an intermediate
    # 上半身1; fold the middle spine into 上半身.
    "cf_j_spine02": "上半身",
    "cf_j_spine03": "上半身2",
    "cf_j_hips": "下半身",
    "cf_j_neck": "首",
    "cf_j_head": "頭",
    # MMD's 左目/右目 are eyeball bones.  The reference model weights only the
    # iris/pupil shell (its 「眼睛」 material) to them; the eye-white, lids,
    # lashes and face skin stay on the head.  KKBP keeps those parts on
    # cf_J_Eye_rz_* and only the iris on cf_J_hitomi_tx_*.  Mapping Eye_rz to
    # 左目/右目 would make the whole eye rotate with the eye bone.
    "cf_J_hitomi_tx_L": "左目",
    "cf_J_hitomi_tx_R": "右目",
    "cf_J_Chin_Base": "あご",
    "cf_j_tang_01": "舌１",
    "cf_j_tang_02": "舌２",
    "cf_j_tang_03": "舌３",
}

FINGER_BASE = {
    "thumb": ("親指", "０"),
    "index": ("人指", "１"),
    "middle": ("中指", "１"),
    "ring": ("薬指", "１"),
    "little": ("小指", "１"),
}
DIGIT = "０１２３"

# source side, standard side prefix, sign of X for the A-pose rotation
SIDES = {"L": ("左", -1.0), "R": ("右", 1.0)}

ACCESSORY_ROOT_PREFIXES = ("acs_", "N_move", "N_chouisei", "ca_slot")
# KKBP appends a numeric instance ID to repeated object names. Only these
# garment transforms are safe to omit as a group. Unknown joints stay intact.
_CLOTHING_ROOT = re.compile(r"cf_o_root(?: [0-9]+)?")
_CLOTHING_OBJECT = re.compile(
    r"(?:bodytights|clothes_[0-9]+|n_(?:top|bot)_[a-z]|"
    r"o_(?:bra|inner|body_[a-z0-9_]+_(?:top|bot))_[a-z])(?: [0-9]+)?"
)


def is_accessory_bone(bones: list[pmx.Bone], index: int) -> bool:
    """Recognize KKBP attachments in either the source or the saved PMX.

    Ribbon joints such as cf_acs_10_ribon_00 can sit several hair joints
    below a slot and have no direct weights. Garment object roots can also
    hold live joints. Both require an actual accessory ancestor.
    """
    bone = bones[index]
    if bone.name.startswith(ACCESSORY_ROOT_PREFIXES + ("a_n_",)):
        return True
    if not bone.name.startswith("cf_acs_") and not _CLOTHING_ROOT.fullmatch(bone.name):
        return False
    seen = {index}
    parent = bone.parent
    while 0 <= parent < len(bones) and parent not in seen:
        seen.add(parent)
        ancestor = bones[parent]
        if ancestor.name.startswith(ACCESSORY_ROOT_PREFIXES):
            return True
        parent = ancestor.parent
    return False


def _finger_names(prefix: str, kind: str) -> list[str]:
    jp, start = FINGER_BASE[kind]
    n = int(start)
    return [f"{prefix}{jp}{DIGIT[n + i]}" for i in range(3)]


for _side, (_prefix, _sign) in SIDES.items():
    SOURCE_TO_STANDARD.update({
        f"cf_j_shoulder_{_side}": f"{_prefix}肩",
        f"cf_j_arm00_{_side}": f"{_prefix}腕",
        f"cf_j_forearm01_{_side}": f"{_prefix}ひじ",
        f"cf_j_hand_{_side}": f"{_prefix}手首",
        f"cf_j_thigh00_{_side}": f"{_prefix}足",
        f"cf_j_leg01_{_side}": f"{_prefix}ひざ",
        f"cf_j_leg03_{_side}": f"{_prefix}足首",
        # Reference MMD foot has 足首 -> つま先 directly; the KKBP foot-base
        # joint's weights follow 足首.
        f"cf_j_foot_{_side}": f"{_prefix}足首",
        f"cf_j_toes_{_side}": f"{_prefix}つま先",
    })
    for _kind in FINGER_BASE:
        _names = _finger_names(_prefix, _kind)
        for _i in range(3):
            SOURCE_TO_STANDARD[f"cf_j_{_kind}{_i + 1:02d}_{_side}"] = _names[_i]

# Source bones intentionally removed from the final hierarchy.  Their weighted
# skin descendants are re-parented to the nearest standard ancestor.
DROP_SOURCE = {
    "BodyTop", "p_cf_body_bone", "cf_t_root", "cf_j_root", "cf_n_height",
    "cf_j_waist01", "cf_j_waist02",
}

# VMDs produced for TDA-style models often contain tracks for these helper
# bones.  They are part of the MMD standard and are cheap to provide.
REQUIRED_VMD_BONES = {
    "全ての親", "センター", "グルーブ", "腰", "上半身", "上半身2", "首", "頭",
    "両目", "左目", "右目", "下半身",
    "左肩P", "左肩", "左肩C", "左腕", "左腕捩", "左腕捩1", "左腕捩2", "左腕捩3",
    "左ひじ", "左手捩", "左手捩1", "左手捩2", "左手捩3", "左手首", "左手先",
    "右肩P", "右肩", "右肩C", "右腕", "右腕捩", "右腕捩1", "右腕捩2", "右腕捩3",
    "右ひじ", "右手捩", "右手捩1", "右手捩2", "右手捩3", "右手首", "右手先",
    "左足", "左ひざ", "左足首", "左つま先",
    "右足", "右ひざ", "右足首", "右つま先",
    "左足IK親", "左足ＩＫ", "左つま先ＩＫ", "右足IK親", "右足ＩＫ", "右つま先ＩＫ",
    "腰キャンセル左", "腰キャンセル右",
}
for _side, (_prefix, _sign) in SIDES.items():
    for _kind in FINGER_BASE:
        REQUIRED_VMD_BONES.update(_finger_names(_prefix, _kind)[:3])

# The MMD floor is 200 iterations for a two-bone leg IK in current models.
KNEE_MIN = (-2.967, 0.0, 0.0)
KNEE_MAX = (-0.009, 0.0, 0.0)

# PMX local axes are part of the standard rig's rotation behaviour.  The
# reference's eye bones use these axes so that the usual eye Y/Z rotations
# look left/right instead of rolling the iris.  Blender's MMD Tools also
# imports these as bone roll.  Keep the reference values verbatim.
EYE_LOCAL_AXES = {
    "両目": ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
    "左目": ((0.9546290040016174, -0.008128216490149498, 0.29768693447113037),
             (0.297441691160202, -0.02285139076411724, -0.9544664621353149)),
    "右目": ((0.9546290040016174, 0.008128216490149498, -0.29768693447113037),
             (-0.297441691160202, -0.02285139076411724, -0.9544664621353149)),
}

# Arm/thumb local axes from the same reference model.  The four long fingers
# are intentionally left on the target's display-derived axes because the two
# supplied references use different finger rolls.
REFERENCE_LOCAL_AXES = {
    '左肩': ((0.9686674475669861, -0.2479798048734665, 0.013762223534286022), (-0.01334275770932436, 0.003372152568772435, 0.9999053478240967)),
    '左腕': ((0.7941191792488098, -0.607642650604248, 0.01204967312514782), (-0.00956721231341362, 0.00732550909742713, 0.9999274015426636)),
    '左ひじ': ((0.7962391972541809, -0.6047093272209167, -0.018159763887524605), (0.014459740370512009, -0.010986033827066422, 0.9998350739479065)),
    '左手首': ((0.7711225152015686, -0.6352131962776184, 0.04329310357570648), (-0.03341398760676384, 0.02752813883125782, 0.9990624785423279)),
    '左手先': ((-0.06861615180969238, -0.03126109018921852, 0.9971532821655273), (0.7806169390678406, -0.6240760087966919, 0.034150853753089905)),
    '左親指０': ((0.1585986316204071, -0.6832157969474792, -0.7127851843833923), (-0.8707247972488403, 0.24357496201992035, -0.4272114932537079)),
    '左親指１': ((0.5602061748504639, -0.7351472973823547, -0.38174277544021606), (-0.8241901993751526, -0.5408176183700562, -0.16800808906555176)),
    '左親指２': ((0.5656850337982178, -0.7071069478988647, -0.4242642819881439), (-0.8167450428009033, -0.5513782501220703, -0.17002855241298676)),
    '左人指１': ((0.6413907408714294, -0.7664170861244202, -0.034969303756952286), (-0.022442717105150223, 0.02681746706366539, -0.9993883371353149)),
    '左人指２': ((0.6555051207542419, -0.7545047402381897, -0.03218163549900055), (-0.021106161177158356, 0.024293778464198112, -0.9994820356369019)),
    '左人指３': ((0.6332472562789917, -0.7739495635032654, 0.0), (0.0, 0.0, -1.0)),
    '左中指１': ((0.6726266145706177, -0.7398647665977478, 0.01317713875323534), (0.008864063769578934, -0.009750145487487316, -0.9999131560325623)),
    '左中指２': ((0.6542416214942932, -0.7562642097473145, -0.005691313650459051), (-0.003723554778844118, 0.004304205998778343, -0.9999837875366211)),
    '左中指３': ((0.6332472562789917, -0.7739495635032654, 0.0), (0.0, 0.0, -1.0)),
    '左薬指１': ((0.6633571982383728, -0.746023416519165, 0.05836334824562073), (0.03878185898065567, -0.04361477121710777, -0.9982954263687134)),
    '左薬指２': ((0.6414148211479187, -0.7670607566833496, 0.014307310804724693), (0.009177863597869873, -0.010975700803101063, -0.9998976588249207)),
    '左薬指３': ((0.6982917189598083, -0.7158132791519165, 0.0), (0.0, 0.0, -1.0)),
    '左小指１': ((0.640095055103302, -0.7603126168251038, 0.11046770215034485), (0.07114525139331818, -0.08450719714164734, -0.9938796758651733)),
    '左小指２': ((0.69652259349823, -0.7130493521690369, 0.08010533452033997), (0.055975064635276794, -0.057303208857774734, -0.9967864751815796)),
    '左小指３': ((0.6982917189598083, -0.7158132791519165, 0.0), (0.0, 0.0, -1.0)),
    '右肩': ((-0.9686674475669861, -0.24797965586185455, 0.013762220740318298), (0.013332359492778778, 0.00341275823302567, 0.9999052882194519)),
    '右腕': ((-0.7941191792488098, -0.6076425909996033, 0.012049672193825245), (0.009570947848260403, 0.0073206257075071335, 0.9999274015426636)),
    '右ひじ': ((-0.7962391376495361, -0.6047093868255615, -0.0181597713381052), (-0.014462211169302464, -0.010982791893184185, 0.9998350739479065)),
    '右手首': ((-0.7711226344108582, -0.6352129578590393, 0.04329310730099678), (0.033415358513593674, 0.027526484802365303, 0.9990624785423279)),
    '右手先': ((-0.06861591339111328, 0.031261030584573746, -0.9971532225608826), (-0.78061842918396, -0.6240742802619934, 0.0341508612036705)),
    '右親指０': ((-0.15859998762607574, -0.6832188367843628, -0.7127819061279297), (0.8707271218299866, 0.24356834590435028, -0.42721033096313477)),
    '右親指１': ((-0.5602067112922668, -0.735148012638092, -0.381740540266037), (0.824190080165863, -0.5408178567886353, -0.16800843179225922)),
    '右親指２': ((-0.5656850337982178, -0.7071069478988647, -0.4242642819881439), (0.8167450428009033, -0.5513782501220703, -0.17002855241298676)),
    '右人指１': ((-0.6413907408714294, -0.7664170861244202, -0.034969303756952286), (0.022442717105150223, 0.02681746706366539, -0.9993883371353149)),
    '右人指２': ((-0.6555051207542419, -0.7545047402381897, -0.03218163549900055), (0.021106159314513206, 0.024293778464198112, -0.9994820356369019)),
    '右人指３': ((-0.6332472562789917, -0.7739495635032654, 0.0), (-0.0, 0.0, -1.0)),
    '右中指１': ((-0.6726266145706177, -0.7398647665977478, 0.01317713875323534), (-0.008864063769578934, -0.009750145487487316, -0.9999131560325623)),
    '右中指２': ((-0.6542416214942932, -0.7562642097473145, -0.005691313650459051), (0.003723554778844118, 0.004304205998778343, -0.9999837875366211)),
    '右中指３': ((-0.6332472562789917, -0.7739495635032654, 0.0), (-0.0, 0.0, -1.0)),
    '右薬指１': ((-0.6633571982383728, -0.746023416519165, 0.05836334824562073), (-0.03878185898065567, -0.04361477121710777, -0.9982954263687134)),
    '右薬指２': ((-0.6414148211479187, -0.7670607566833496, 0.014307310804724693), (-0.009177863597869873, -0.010975700803101063, -0.9998976588249207)),
    '右薬指３': ((-0.6982917189598083, -0.7158132791519165, 0.0), (-0.0, 0.0, -1.0)),
    '右小指１': ((-0.640095055103302, -0.7603126168251038, 0.11046770215034485), (-0.07114525139331818, -0.08450719714164734, -0.9938796758651733)),
    '右小指２': ((-0.69652259349823, -0.7130493521690369, 0.08010533452033997), (-0.055975064635276794, -0.057303208857774734, -0.9967864751815796)),
    '右小指３': ((-0.6982917189598083, -0.7158132791519165, 0.0), (-0.0, 0.0, -1.0)),
}


# Normalized longitudinal stations from the TDA-style reference skin. Both
# sides and all sleeve layers share the same curve. t = 0 at the shoulder,
# 1 at the elbow and 2 at the wrist. Keep a single elbow transition so that
# switching from the upper arm to the forearm does not jump between bones.
# Weights are fractions of the arm's share, excluding e.g. the shoulder.
# Between rings, blend adjacent rotations to limit pinching at large angles.
# The elbow transition and first forearm ring also use three-way blends.
ARM_PROFILE = (
    (0.128, {"腕": 1.0}),
    (0.182, {"腕": 17/19, "腕捩1": 2/19}),  # .85/.10 with .05 on the shoulder
    (0.258, {"腕": .40, "腕捩1": .60}),
    (0.339, {"腕捩1": 1.0}),
    (0.349, {"腕捩1": .95, "腕捩2": .05}),
    (0.494, {"腕捩1": .15, "腕捩2": .85}),
    (0.529, {"腕捩2": 1.0}),
    (0.644, {"腕捩2": .50, "腕捩3": .50}),
    (0.734, {"腕捩3": 1.0}),
    (0.832, {"腕捩3": .45, "腕捩": .55}),
    (0.896, {"腕捩": 1.0}),
    (0.899, {"腕捩": .98, "ひじ": .02}),
    (0.923, {"腕捩": .90, "ひじ": .10}),
    (0.960, {"腕捩": .81, "ひじ": .19}),
    (0.990, {"腕捩": .67, "ひじ": .33}),
    (1.000, {"腕捩": .61, "ひじ": .39}),
    (1.020, {"腕捩": .47, "ひじ": .53}),
    (1.045, {"腕捩": .28, "ひじ": .72}),
    (1.071, {"腕捩": .13, "ひじ": .87}),
    (1.085, {"腕捩": .11, "ひじ": .89}),
    (1.104, {"ひじ": .82, "手捩1": .18}),
    (1.136, {"ひじ": .66, "手捩1": .34}),
    (1.171, {"ひじ": .49, "手捩1": .51}),
    (1.249, {"ひじ": .09, "手捩1": .91}),
    (1.267, {"ひじ": .05, "手捩1": .85, "手捩2": .10}),
    (1.290, {"手捩1": .90, "手捩2": .10}),
    (1.420, {"手捩1": .50, "手捩2": .50}),
    (1.517, {"手捩2": 1.0}),
    (1.663, {"手捩2": .25, "手捩3": .75}),
    (1.723, {"手捩3": 1.0}),
    (1.814, {"手捩3": .50, "手捩": .50}),
    (1.904, {"手捩": 1.0}),
    (1.913, {"手捩": .95, "手首": .05}),
    (1.968, {"手捩": .70, "手首": .30}),
    (2.008, {"手捩": .35, "手首": .65}),
    (2.054, {"手捩": .13, "手首": .87}),
    (2.100, {"手首": 1.0}),
)
ARM_STATIONS = tuple(t for t, _ in ARM_PROFILE)


@dataclass
class BoneSpec:
    name: str
    parent: str | None
    position: tuple
    source: str | None = None
    is_ik: bool = False
    ik_target: str | None = None
    ik_loop: int = 40
    ik_angle: float = 2.0
    ik_links: list[tuple[str, tuple | None, tuple | None]] = field(default_factory=list)
    # (target bone name, factor) for PMX append rotation, e.g. the standard
    # 腕捩1/2/3 helpers following 腕捩.
    additional_rotate: tuple[str, float] | None = None
    # PMX local axes.  MMD's local rotations use these axes; without them
    # Blender/MMD Tools falls back to a display-connection-derived roll.
    local_axis_x: tuple | None = None
    local_axis_z: tuple | None = None
    fixed_axis: tuple | None = None


def _rotate_z(v, angle):
    c, s = math.cos(angle), math.sin(angle)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _normalize(a):
    length = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if length < 1e-12:
        return (0.0, 0.0, 0.0)
    return (a[0] / length, a[1] / length, a[2] / length)


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _toe_ik_position(thigh, knee, ankle, toe):
    """Place the IK control on the ankle-to-toe ray, leaving the effector alone.

    KK's toe joint sits above the sole. At that short radius a standard VMD
    translation can take the control straight through the ankle. Project the
    ray to the same ground plane used by 足IK親. Bound the reach by the
    reference control/leg ratio for high heels and shallow rays. Never pull an
    existing target closer or change the neutral direction of the foot.
    """
    drop = ankle[1] - toe[1]
    reach = math.dist(ankle, toe)
    if toe[1] <= 0 or drop <= 1e-8 or reach <= 1e-8:
        return toe
    leg = math.dist(thigh, knee) + math.dist(knee, ankle)
    max_reach = min(leg * 0.23, reach * 2.0)
    if max_reach <= reach:
        return toe
    return _lerp(ankle, toe, min(ankle[1] / drop, max_reach / reach))


def _mat3_mul(a, b):
    return tuple(
        tuple(sum(a[row][k] * b[k][col] for k in range(3)) for col in range(3))
        for row in range(3)
    )


def _mat3_vec(a, v):
    return tuple(a[row][0] * v[0] + a[row][1] * v[1] + a[row][2] * v[2]
                 for row in range(3))


def _mat3_quat(q):
    """Unity quaternion (w, x, y, z) to a 3x3 rotation matrix."""
    w, x, y, z = (float(v) for v in q)
    length = math.sqrt(w * w + x * x + y * y + z * z)
    if length < 1e-12:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    w, x, y, z = w / length, x / length, y / length, z / length
    return (
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)),
        (2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)),
        (2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)),
    )


def _swap_yz(a):
    """Conjugate a game-space matrix for the PMX (x, z, y) axis mapping."""
    return (
        (a[0][0], a[0][2], a[0][1]),
        (a[2][0], a[2][2], a[2][1]),
        (a[1][0], a[1][2], a[1][1]),
    )


def _rotation_scale_matrices(world_rotation, world_scale, global_scale):
    """Return (A, N) for a scaled bone in PMX coordinates.

    A maps positions and morph offsets; N is the corresponding inverse-
    transpose normal matrix.  FinalBoneInfo keeps the bone scale/rotation
    axes in the same Y-up bone space as the PMX export; worldPosition is
    converted separately.  The important part is that the scale axes follow
    the bone's world rotation (for example cf_J_Eye_rz_L/R and eyebrow
    bones), not world X/Y/Z.  The global height scale is factored out so the
    MMD body/head proportion stays compatible with the rest of the bridge.
    """
    scale = [float(v) / global_scale for v in world_scale]
    rotation = _mat3_quat(world_rotation)
    # R * S * R^T : non-uniform local scale expressed in world axes.
    a = [[0.0, 0.0, 0.0] for _ in range(3)]
    n = [[0.0, 0.0, 0.0] for _ in range(3)]
    for i in range(3):
        for j in range(3):
            a[i][j] = sum(
                rotation[i][k] * scale[k] * rotation[j][k] for k in range(3)
            )
            n[i][j] = sum(
                rotation[i][k] * (1.0 / max(abs(scale[k]), 1e-8)) * rotation[j][k]
                for k in range(3)
            )
    return tuple(tuple(row) for row in a), tuple(tuple(row) for row in n)


def _mat4_identity():
    return ((1.0, 0.0, 0.0, 0.0),
            (0.0, 1.0, 0.0, 0.0),
            (0.0, 0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0, 1.0))


def _mat4_mul(a, b):
    return tuple(
        tuple(sum(a[row][k] * b[k][col] for k in range(4)) for col in range(4))
        for row in range(4)
    )


def _mat4_scale(scale):
    return ((float(scale[0]), 0.0, 0.0, 0.0),
            (0.0, float(scale[1]), 0.0, 0.0),
            (0.0, 0.0, float(scale[2]), 0.0),
            (0.0, 0.0, 0.0, 1.0))


def _mat4_rigid_inverse(m):
    # KKBP EditBoneInfo rest matrices are orthonormal (scale is applied later
    # as the pose bone scale), so inverse = transpose rotation + -R^T t.
    r = ((m[0][0], m[1][0], m[2][0]),
         (m[0][1], m[1][1], m[2][1]),
         (m[0][2], m[1][2], m[2][2]))
    t = (m[0][3], m[1][3], m[2][3])
    bt = tuple(-sum(r[i][k] * t[k] for k in range(3)) for i in range(3))
    return ((r[0][0], r[0][1], r[0][2], bt[0]),
            (r[1][0], r[1][1], r[1][2], bt[1]),
            (r[2][0], r[2][1], r[2][2], bt[2]),
            (0.0, 0.0, 0.0, 1.0))


def _mat4_axis_swap(m):
    # Same (x, z, y) conversion used by the PMX bridge for game/Blender
    # positions.  Conjugating a transform maps between the Z-up edit rig and
    # the Y-up PMX source mesh.
    order = (0, 2, 1, 3)
    return tuple(
        tuple(m[order[row]][order[col]] for col in range(4))
        for row in range(4)
    )


def _mat4_edit(e):
    return ((e[0], e[1], e[2], e[3]),
            (e[4], e[5], e[6], e[7]),
            (e[8], e[9], e[10], e[11]),
            (e[12], e[13], e[14], e[15]))


def _cofactor3(a):
    return (
        (a[1][1] * a[2][2] - a[1][2] * a[2][1],
         -(a[1][0] * a[2][2] - a[1][2] * a[2][0]),
         a[1][0] * a[2][1] - a[1][1] * a[2][0]),
        (-(a[0][1] * a[2][2] - a[0][2] * a[2][1]),
         a[0][0] * a[2][2] - a[0][2] * a[2][0],
         -(a[0][0] * a[2][1] - a[0][1] * a[2][0])),
        (a[0][1] * a[1][2] - a[0][2] * a[1][1],
         -(a[0][0] * a[1][2] - a[0][2] * a[1][0]),
         a[0][0] * a[1][1] - a[0][1] * a[1][0]),
    )


def _mat3_from_affine(m):
    return ((m[0][0], m[0][1], m[0][2]),
            (m[1][0], m[1][1], m[1][2]),
            (m[2][0], m[2][1], m[2][2]))


class RigBuilder:
    """Transform the T-pose KKBP rig and PMX vertices into an MMD A-pose rig."""

    def __init__(self, base: pmx.Model, outfit: pmx.Model | None, angle: float = 37.5,
                 scale: float = 12.5, bone_scales: dict | None = None,
                 face_shape: bool = True, bone_info: dict | None = None,
                 edit_bone_info: dict | None = None,
                 preserve_extras: bool = True):
        self.base = base
        self.outfit = outfit
        self.models = [base] + ([outfit] if outfit is not None else [])
        self.angle = math.radians(float(angle))
        self.scale = float(scale)
        self.bone_scales = bone_scales or {}
        self.bone_info = bone_info or {}
        self.edit_bone_info = edit_bone_info or {}
        self.face_shape = bool(face_shape)
        self.preserve_extras = bool(preserve_extras)
        if self.angle < 0 or self.angle > math.radians(75):
            raise ValueError("A-pose angle must be between 0 and 75 degrees")
        self.by_name = {b.name: i for i, b in enumerate(base.bones)}
        self.source_bones = base.bones
        self._build_children()
        self._find_accessory_hair_bones()
        self._find_preserved_extra_bones()
        if self.edit_bone_info:
            self._apply_kkbp_pose()
        else:
            self._apply_head_face_scale_world()
            self._apply_accessory_hair_scale()
        self._build_arm_chains()
        self._apply_apose()
        self._build_keep_set()
        self._build_specs()
        self._apply_reference_local_axes()
        self._build_bones()
        self._build_source_maps()
        self.arm_profile_data = []
        self._prune_unused()
        self._build_arm_profile_data()
        self._set_display_connections()

    # ------------------------------------------------------------------
    # source hierarchy / A-pose
    # ------------------------------------------------------------------
    def _build_children(self):
        self.children = [[] for _ in self.source_bones]
        for i, b in enumerate(self.source_bones):
            if 0 <= b.parent < len(self.source_bones):
                self.children[b.parent].append(i)

    def _descendants(self, root_i: int):
        out = {root_i}
        stack = [root_i]
        while stack:
            i = stack.pop()
            for c in self.children[i]:
                if c not in out:
                    out.add(c)
                    stack.append(c)
        return out

    def _find_accessory_hair_bones(self):
        """Find hair meshes attached through a KKBP accessory slot.

        Koikatsu accessory hair keeps its transform scale on a parallel root
        chain named like ``0 Rio hair`` / ``00 Miyo_hair_00``.  PMX has no bone
        scale, so the scale has to be baked into the vertices and child joints.
        The normal character hair (e.g. 千佳) has no such root and stays on the
        92-bone standard skeleton.
        """
        roots = [i for i, b in enumerate(self.source_bones)
                 if re.match(r"^0+\s*.*hair", b.name, re.I)]
        self.accessory_hair_roots = roots
        bones = set()
        for root in roots:
            bones |= self._descendants(root)
        if roots:
            # Keep the complete hair rig for accessory-hair characters,
            # including the base hair chain which can be shared with the
            # accessory hair.  Characters without accessory hair keep the
            # original 92-bone skeleton.
            for i, b in enumerate(self.source_bones):
                if re.search(r"hair|髪", b.name, re.I):
                    bones.add(i)
        self.accessory_hair_bones = bones
        self.accessory_hair_names = {self.source_bones[i].name for i in bones}

    def _slot_clothing_branches(self, weighted: set[str], hair: set[int]) -> tuple[set[int], bool]:
        """Distinguish inert garment objects from live slot hierarchies.

        Some slots contain a copy of the clothing object tree. Only omit a
        whole, known, unweighted tree before building indices and bone tails.
        An unweighted parent or tip in a live chain must still be preserved.
        """
        bones = self.source_bones
        roots = [i for i, b in enumerate(bones)
                 if _CLOTHING_ROOT.fullmatch(b.name) and is_accessory_bone(bones, i)]
        if not roots:
            return set(), False

        protected = hair.copy()
        for model in self.models:
            for i, b in enumerate(model.bones):
                if b.is_ik:
                    protected.update((i, b.ik_target))
                    protected.update(link.target for link in b.ik_links)
                if b.additional_transform is not None:
                    protected.update((i, b.additional_transform[0]))
                if b.external_key is not None:
                    protected.add(i)

        skipped = set()
        live = False
        for root in roots:
            branch = self._descendants(root)
            if (branch.isdisjoint(protected)
                    and all(bones[j].name not in weighted for j in branch)
                    and all(_CLOTHING_OBJECT.fullmatch(bones[j].name) for j in branch if j != root)):
                skipped.update(branch)
            else:
                live = True
        return skipped, live

    def _find_preserved_extra_bones(self):
        """Collect skirt and accessory chains for the final PMX skeleton.

        KKBP's PMX keeps the full skirt chain (``cf_j_sk_*``), accessory
        attachment chains (``acs_*`` / ``N_move`` / ``N_chouisei`` /
        ``ca_slot*``) and their anchor ancestors.  They have no MMD standard
        names, but equipment/skirt vertices are weighted to them.  Preserve
        these chains (instead of folding the weights onto the hips/head) so
        MMD and Blender users can pose skirts and accessories.
        """
        selected = set(getattr(self, "accessory_hair_bones", set()))
        # Hair chains are not tied to a single accessory-root naming scheme.
        # Asuna, for example, stores the fringe under N_move/ca_slot/*root*
        # chains without a "0...hair" root.  Keep every source hair/髪 bone so
        # the fringe and its controls survive in the final skeleton.
        for i, bone in enumerate(self.source_bones):
            if re.search(r"hair|髪", bone.name, re.I):
                selected.add(i)

        self.skipped_clothing_objects = []
        if self.preserve_extras:
            weighted = set()
            for model in self.models:
                for v in model.vertices:
                    for bi, _w in v.normalized():
                        weighted.add(self.source_bones[bi].name)

            skipped, live_clothing = self._slot_clothing_branches(weighted, selected)
            has_skirt = any(name.startswith("cf_j_sk_") for name in weighted)
            has_accessory = (
                live_clothing or bool(getattr(self, "accessory_hair_roots", ()))
                or any(is_accessory_bone(self.source_bones, self.by_name[name])
                       for name in weighted)
            )
            if has_skirt:
                for i, bone in enumerate(self.source_bones):
                    if bone.name.startswith("cf_j_sk_"):
                        selected.add(i)
            if has_accessory:
                accessory_roots = set()
                for i, bone in enumerate(self.source_bones):
                    name = bone.name
                    if name.startswith(ACCESSORY_ROOT_PREFIXES):
                        selected.add(i)
                        accessory_roots.add(i)
                    elif name.startswith("a_n_") and name in weighted:
                        selected.add(i)
                # Accessory hair is often weighted to root/joint chains
                # (root 18150 -> joint1..jointN) whose names do not contain
                # "hair".  Keep the complete accessory subtree, not just the
                # N_move/ca_slot parents.
                for i in list(accessory_roots):
                    selected |= self._descendants(i)
                selected.difference_update(skipped)
                self.skipped_clothing_objects = [self.source_bones[i].name for i in sorted(skipped)]

        # Keep the non-cf_ anchor/slot ancestors that connect an accessory to
        # the body (a_n_headside, ca_slot, N_chouisei, N_move, ...).  Stop at
        # cf_* so we do not pull the complete face/skin helper hierarchy in.
        base_selected = set(selected)
        for i in base_selected:
            p = self.source_bones[i].parent
            seen = set()
            while 0 <= p < len(self.source_bones) and p not in seen:
                seen.add(p)
                pn = self.source_bones[p].name
                if pn in SOURCE_TO_STANDARD or pn.startswith("cf_"):
                    break
                if pn.startswith(("N_", "ca_slot", "a_n_")) or "hair" in pn.lower():
                    selected.add(p)
                else:
                    break
                p = self.source_bones[p].parent

        self.extra_selected_bones = selected
        self.extra_selected_names = {self.source_bones[i].name for i in selected}

    def _apply_head_face_scale(self):
        """Bake KKBP head/face bone scales into head-linked geometry.

        Koikatsu expresses the character's face shape through local scales on
        the head/face bones (cheeks, chin, jaw, eyes, ears, …).  KKBP writes
        those scales to KK_FinalBoneInfo.json, but PMX has no bone-scale
        channel.  Keeping the raw KKBP face mesh therefore produces the wrong
        face (for example Seia's broad raw face instead of the narrow game
        face).  This pass applies the rest-pose scale hierarchy to source
        vertices and joints, exactly as the game's skinning does.

        Only the cf_s_head subtree is affected.  Accessory N_move/root scales
        are intentionally left for _apply_accessory_hair_scale so they are not
        applied twice.  Local rotations in this subtree are identity in KKBP
        for the face chain; the scale part is diagonal and can be represented
        without a full 4x4 matrix.
        """
        self.head_face_transforms: dict[int, tuple[tuple[float, float, float],
                                                    tuple[float, float, float]]] = {}
        self.head_face_linear: dict[int, tuple[float, float, float]] = {}
        self.head_face_scale_bones: list[str] = []
        self.head_face_scaled_vertices = 0
        if not self.face_shape:
            return

        head_i = self.by_name.get("cf_s_head")
        if head_i is None:
            return
        desc = self._descendants(head_i)
        local_scales: dict[int, tuple[float, float, float]] = {}
        for i in desc:
            b = self.source_bones[i]
            # Hair/accessory roots use N_move or 0... names; their scales are
            # baked later by _apply_accessory_hair_scale.
            if not b.name.startswith("cf_"):
                continue
            s = self.bone_scales.get(b.name)
            if s and max(abs(v - 1.0) for v in s) > 1e-6:
                local_scales[i] = s
                self.head_face_scale_bones.append(b.name)
        if not local_scales:
            return

        # Scaled world affine for every source joint: A is diagonal, t is the
        # scaled joint origin.  Source PMX positions are global; local offsets
        # are differences between parent and child positions.
        ws_a: dict[int, tuple[float, float, float]] = {}
        ws_t: dict[int, tuple[float, float, float]] = {}
        visiting: set[int] = set()

        def calc(i: int):
            if i in ws_a:
                return ws_a[i], ws_t[i]
            if i in visiting:
                raise ValueError(f"骨骼层级存在循环: {self.source_bones[i].name}")
            visiting.add(i)
            p = self.source_bones[i].parent
            pos = tuple(self.source_bones[i].position)
            s = local_scales.get(i, (1.0, 1.0, 1.0))
            if i == 0 or p < 0 or p == i or p >= len(self.source_bones):
                a = s
                t = pos
            else:
                pa, pt = calc(p)
                ppos = tuple(self.source_bones[p].position)
                off = (pos[0] - ppos[0], pos[1] - ppos[1], pos[2] - ppos[2])
                a = (pa[0] * s[0], pa[1] * s[1], pa[2] * s[2])
                t = (pt[0] + pa[0] * off[0],
                     pt[1] + pa[1] * off[1],
                     pt[2] + pa[2] * off[2])
            visiting.discard(i)
            ws_a[i] = a
            ws_t[i] = t
            return a, t

        # The T(i) = Ws(i) * Ws_unscaled(i)^-1 transform maps an unscaled
        # vertex to its scaled position.  Because Ws_unscaled is translation
        # only, its A part is Ws.A and its translation is t - A * source_pos.
        transforms: dict[int, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}
        for i in range(len(self.source_bones)):
            calc(i)
        for i in desc:
            a = ws_a.get(i)
            t = ws_t.get(i)
            if a is None or t is None:
                continue
            if max(abs(v - 1.0) for v in a) < 1e-8 and max(abs(v) for v in t) < 1e-12:
                continue
            p = self.source_bones[i].position
            tt = (t[0] - a[0] * p[0],
                  t[1] - a[1] * p[1],
                  t[2] - a[2] * p[2])
            if max(abs(v - 1.0) for v in a) > 1e-8 or max(abs(v) for v in tt) > 1e-12:
                transforms[i] = (a, tt)
                self.head_face_linear[i] = a

        if not transforms:
            return
        self.head_face_transforms = transforms

        def scaled_point(point, tr):
            a, t = tr
            return (a[0] * point[0] + t[0],
                    a[1] * point[1] + t[1],
                    a[2] * point[2] + t[2])

        for model in self.models:
            for v in model.vertices:
                pairs = v.normalized()
                if not any(bi in transforms for bi, _ in pairs):
                    continue
                p0 = tuple(v.co)
                n0 = tuple(v.normal)
                p = [0.0, 0.0, 0.0]
                n = [0.0, 0.0, 0.0]
                total = 0.0
                for bi, w in pairs:
                    if w <= 1e-8:
                        continue
                    total += w
                    tr = transforms.get(bi)
                    if tr is None:
                        pp = p0
                        nn = n0
                    else:
                        a, t = tr
                        pp = (a[0] * p0[0] + t[0],
                              a[1] * p0[1] + t[1],
                              a[2] * p0[2] + t[2])
                        # Inverse-transpose of a positive diagonal scale.
                        nn = (n0[0] / max(abs(a[0]), 1e-8),
                              n0[1] / max(abs(a[1]), 1e-8),
                              n0[2] / max(abs(a[2]), 1e-8))
                    p[0] += w * pp[0]
                    p[1] += w * pp[1]
                    p[2] += w * pp[2]
                    n[0] += w * nn[0]
                    n[1] += w * nn[1]
                    n[2] += w * nn[2]
                if total <= 1e-9:
                    continue
                v.co = (p[0] / total, p[1] / total, p[2] / total)
                length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
                if length > 1e-12:
                    v.normal = (n[0] / length, n[1] / length, n[2] / length)
                self.head_face_scaled_vertices += 1

        # Move joints too so retained hair/accessory chains follow the scaled
        # head.  Dropped face joints are irrelevant to the final skeleton.
        for i in desc:
            tr = transforms.get(i)
            if tr is None:
                continue
            b = self.source_bones[i]
            b.position = scaled_point(tuple(b.position), tr)

    def _apply_kkbp_pose(self):
        """Replicate KKBP Importer's pose-scale bake.

        KKBP Importer imports the source PMX, sets edit-bone rest matrices from
        ``KK_EditBoneInfo.json``, assigns the local ``scale`` values from
        ``KK_FinalBoneInfo.json`` to the pose bones and then calls
        ``apply_pose_as_rest_pose_plus``.  The resulting mesh is the actual
        game face/body.  This method performs exactly the same affine skinning
        in the converter (without requiring Blender).
        """
        self.head_face_transforms = {}
        self.head_face_linear = {}
        self.head_face_scale_bones = []
        self.head_face_scaled_vertices = 0
        self.pose_linear = {}
        if not self.face_shape:
            # Preserve the historical raw-mesh mode, but still scale
            # accessory hair roots as the old fallback did.
            self._apply_accessory_hair_scale()
            return

        rest = {}
        for i, bone in enumerate(self.source_bones):
            world = self.edit_bone_info.get(bone.name)
            if world:
                rest[i] = _mat4_edit(world)
        if not rest:
            self._apply_head_face_scale_world()
            self._apply_accessory_hair_scale()
            return

        rest_inv = {i: _mat4_rigid_inverse(m) for i, m in rest.items()}
        scales = {name: tuple(float(x) for x in scale)
                  for name, scale in self.bone_scales.items()}
        # KKBP Importer applies the global height scale too, but this bridge
        # normalises the whole character to its own MMD scale.  Cancel the
        # uniform cf_n_height scale so the body/head proportions stay equal to
        # the reference import.
        if "cf_n_height" in scales:
            scales["cf_n_height"] = (1.0, 1.0, 1.0)

        pose = {}
        visiting = set()

        def get_pose(i):
            if i in pose:
                return pose[i]
            if i in visiting:
                raise ValueError(f"骨骼层级存在循环: {self.source_bones[i].name}")
            visiting.add(i)
            scale = scales.get(self.source_bones[i].name, (1.0, 1.0, 1.0))
            basis = _mat4_scale(scale)
            parent = self.source_bones[i].parent
            if parent >= 0 and parent != i and parent in rest:
                if parent not in rest_inv:
                    rest_inv[parent] = _mat4_rigid_inverse(rest[parent])
                result = _mat4_mul(get_pose(parent),
                                   _mat4_mul(rest_inv[parent],
                                             _mat4_mul(rest[i], basis)))
            else:
                result = _mat4_mul(rest[i], basis)
            visiting.discard(i)
            pose[i] = result
            return result

        transforms = {}
        for i in range(len(self.source_bones)):
            if i not in rest:
                continue
            pose_m = get_pose(i)
            t_z = _mat4_mul(pose_m, rest_inv[i])
            # T_pmx = P * T_z * P, where P swaps Y/Z.
            t_pmx = _mat4_axis_swap(t_z)
            a = _mat3_from_affine(t_pmx)
            transforms[i] = (a, (t_pmx[0][3], t_pmx[1][3], t_pmx[2][3]),
                             _cofactor3(a))
            if max(abs(a[r][c] - (1.0 if r == c else 0.0))
                   for r in range(3) for c in range(3)) > 1e-7:
                self.pose_linear[i] = a
                name = self.source_bones[i].name
                if name.startswith("cf_") and self._is_head_descendant(i):
                    self.head_face_scale_bones.append(name)
                    self.head_face_linear[i] = a

        if not transforms:
            return
        # Every bone's final head position, already in the same PMX space as
        # the vertices (P * pose * P).
        for i, bone in enumerate(self.source_bones):
            if i not in pose:
                continue
            m = _mat4_axis_swap(pose[i])
            bone.position = (m[0][3], m[1][3], m[2][3])

        for model in self.models:
            for v in model.vertices:
                pairs = v.normalized()
                if not pairs:
                    continue
                p0 = tuple(v.co)
                n0 = tuple(v.normal)
                p = [0.0, 0.0, 0.0]
                n = [0.0, 0.0, 0.0]
                total = 0.0
                for bi, weight in pairs:
                    if weight <= 1e-8:
                        continue
                    total += weight
                    tr = transforms.get(bi)
                    if tr is None:
                        pp = p0
                        nn = n0
                    else:
                        a, t, nmat = tr
                        q = _mat3_vec(a, p0)
                        pp = (q[0] + t[0], q[1] + t[1], q[2] + t[2])
                        nn = _mat3_vec(nmat, n0)
                    p[0] += weight * pp[0]
                    p[1] += weight * pp[1]
                    p[2] += weight * pp[2]
                    n[0] += weight * nn[0]
                    n[1] += weight * nn[1]
                    n[2] += weight * nn[2]
                if total <= 1e-9:
                    continue
                v.co = (p[0] / total, p[1] / total, p[2] / total)
                length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
                if length > 1e-12:
                    v.normal = (n[0] / length, n[1] / length, n[2] / length)
                self.head_face_scaled_vertices += 1

        # Keep the old report field useful: accessory hair roots are baked by
        # the same pose pass now.
        roots = getattr(self, "accessory_hair_roots", ())
        self.accessory_hair_scale_roots = [
            f"{self.source_bones[i].name} x "
            f"{scales.get(self.source_bones[i].name, (1.0, 1.0, 1.0))[0]:.3g}*"
            f"{scales.get(self.source_bones[i].name, (1.0, 1.0, 1.0))[1]:.3g}*"
            f"{scales.get(self.source_bones[i].name, (1.0, 1.0, 1.0))[2]:.3g}"
            for i in roots
        ]

    def _is_head_descendant(self, index):
        head = self.by_name.get("cf_s_head")
        if head is None:
            return False
        j = index
        while j >= 0:
            if j == head:
                return True
            parent = self.source_bones[j].parent
            if parent < 0 or parent == j:
                break
            j = parent
        return False

    def _apply_head_face_scale_world(self):
        """Bake game face shape using FinalBoneInfo world rotations.

        The previous implementation used only the diagonal local scales and
        therefore ignored `worldRotation`, parent scale space and the final
        joint positions.  Rotated face/eye bones (for example
        ``cf_J_Eye_rz_L/R``) were scaled along world X/Y/Z instead of their
        own axes, which distorted the eye opening and face contour.  This
        path applies the complete final world scale/rotation hierarchy.
        """
        self.head_face_transforms = {}
        self.head_face_linear = {}
        self.head_face_scale_bones = []
        self.head_face_scaled_vertices = 0
        if not self.face_shape:
            return
        if not self.bone_info:
            # Older exports only have local scales; keep the previous path as
            # a graceful fallback.
            self._apply_head_face_scale()
            return

        head_i = self.by_name.get("cf_s_head")
        if head_i is None:
            return
        desc = self._descendants(head_i)

        height = self.bone_info.get("cf_n_height", {})
        height_scale = height.get("worldScale")
        global_scale = float(height_scale[0]) if height_scale and height_scale[0] > 1e-6 else 1.0

        # A: position/morph matrix, N: inverse-transpose matrix for normals,
        # target: final joint position in PMX space (FinalBoneInfo world
        # positions are Blender Z-up, hence the (x, z, y) mapping).
        matrices: dict[int, tuple[tuple[tuple[float, ...], ...],
                                  tuple[tuple[float, ...], ...],
                                  tuple[float, float, float]]] = {}
        for i in desc:
            bone = self.source_bones[i]
            if not bone.name.startswith("cf_"):
                continue
            entry = self.bone_info.get(bone.name)
            if not entry:
                continue
            world_scale = entry.get("worldScale")
            world_rotation = entry.get("worldRotation") or (1.0, 0.0, 0.0, 0.0)
            if not world_scale or len(world_scale) != 3 or len(world_rotation) != 4:
                continue
            a, n = _rotation_scale_matrices(world_rotation, world_scale, global_scale)
            world_position = entry.get("worldPosition")
            if world_position and len(world_position) == 3:
                target = (world_position[0] / global_scale,
                          world_position[2] / global_scale,
                          world_position[1] / global_scale)
            else:
                target = tuple(bone.position)
            matrices[i] = (a, n, target)
            if max(
                abs(a[r][c] - (1.0 if r == c else 0.0))
                for r in range(3) for c in range(3)
            ) > 1e-6:
                self.head_face_scale_bones.append(bone.name)

        if not matrices:
            return

        def nearest_cf(index: int):
            j = index
            while j >= 0:
                if j in matrices:
                    return j
                parent = self.source_bones[j].parent
                if parent < 0 or parent == j:
                    break
                j = parent
            return None

        transforms = {}
        for i in desc:
            source = nearest_cf(i)
            if source is None:
                continue
            a, n, target = matrices[source]
            p = tuple(self.source_bones[i].position)
            if source != i:
                # Hair/accessory bones inherit the head/face scale around
                # their own final joint; their own N_move/root scales are
                # handled by the accessory pass below.
                target = p
            scaled_p = _mat3_vec(a, p)
            t = tuple(target[k] - scaled_p[k] for k in range(3))
            if max(
                abs(a[r][c] - (1.0 if r == c else 0.0))
                for r in range(3) for c in range(3)
            ) <= 1e-8 and max(abs(v) for v in t) <= 1e-12:
                continue
            transforms[i] = (a, t, n)
            self.head_face_linear[i] = a

        if not transforms:
            return
        self.head_face_transforms = transforms

        def scaled_point(point, tr):
            a, t, _ = tr
            q = _mat3_vec(a, point)
            return (q[0] + t[0], q[1] + t[1], q[2] + t[2])

        for model in self.models:
            for v in model.vertices:
                pairs = v.normalized()
                if not any(bi in transforms for bi, _ in pairs):
                    continue
                p0 = tuple(v.co)
                n0 = tuple(v.normal)
                p = [0.0, 0.0, 0.0]
                n = [0.0, 0.0, 0.0]
                total = 0.0
                for bi, weight in pairs:
                    if weight <= 1e-8:
                        continue
                    total += weight
                    tr = transforms.get(bi)
                    if tr is None:
                        pp = p0
                        nn = n0
                    else:
                        a, t, nmat = tr
                        q = _mat3_vec(a, p0)
                        pp = (q[0] + t[0], q[1] + t[1], q[2] + t[2])
                        nn = _mat3_vec(nmat, n0)
                    p[0] += weight * pp[0]
                    p[1] += weight * pp[1]
                    p[2] += weight * pp[2]
                    n[0] += weight * nn[0]
                    n[1] += weight * nn[1]
                    n[2] += weight * nn[2]
                if total <= 1e-9:
                    continue
                v.co = (p[0] / total, p[1] / total, p[2] / total)
                length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
                if length > 1e-12:
                    v.normal = (n[0] / length, n[1] / length, n[2] / length)
                self.head_face_scaled_vertices += 1

        # Source joints already carry the game's shape positions; applying T
        # to a joint leaves its position unchanged.  Update them anyway so
        # any future caller that moves joints stays consistent.
        for i in desc:
            tr = transforms.get(i)
            if tr is None:
                continue
            bone = self.source_bones[i]
            bone.position = scaled_point(tuple(bone.position), tr)

    def _apply_accessory_hair_scale(self):
        """Bake accessory-root scale into hair/accessory vertices and joints.

        Source hair geometry is stored in the accessory's unscaled local
        space, while the game scales it at the accessory roots.  The effective
        scale is the product of the hair root and its Koikatsu accessory
        N_move parent(s); for example Miyo is ``0.202 * 0.91`` while Rio's
        hair is ``1.13`` and the halo is ``1.32``.  PMX cannot represent that
        scale, so without this pass accessories are exported at the wrong
        size (and Miyo's hair is several times too large).
        """
        self.accessory_hair_scale_roots = []
        for root in getattr(self, "accessory_hair_roots", []):
            root_name = self.source_bones[root].name
            scale = [1.0, 1.0, 1.0]
            origin_i = root
            i = root
            seen = set()
            # Include the hair accessory root plus its N_move attachment
            # chain.  Stop at the character/body hierarchy; those bone scales
            # are already represented by the source mesh proportions.
            while 0 <= i < len(self.source_bones) and i not in seen:
                seen.add(i)
                name = self.source_bones[i].name
                if i == root or name.startswith("N_move") or name.startswith("0"):
                    s = self.bone_scales.get(name)
                    if s:
                        scale = [scale[0] * s[0], scale[1] * s[1], scale[2] * s[2]]
                        origin_i = i
                parent = self.source_bones[i].parent
                if i != root and not (name.startswith("N_move") or name.startswith("0")):
                    break
                i = parent
            if max(abs(s - 1.0) for s in scale) < 1e-4:
                continue
            self.accessory_hair_scale_roots.append(root_name + " x " + "*".join(f"{s:.3f}" for s in scale))
            desc = self._descendants(root)
            origin = tuple(self.source_bones[origin_i].position)
            # Accessory vertices are almost entirely on the accessory chain.
            # Use a majority test so a stray blended vertex cannot distort
            # the rest of the outfit.
            for model in self.models:
                for v in model.vertices:
                    weight = sum(w for bi, w in v.normalized() if bi in desc)
                    if weight <= 0.5:
                        continue
                    p = v.co
                    v.co = (origin[0] + (p[0] - origin[0]) * scale[0],
                            origin[1] + (p[1] - origin[1]) * scale[1],
                            origin[2] + (p[2] - origin[2]) * scale[2])
            for i in desc:
                b = self.source_bones[i]
                p = b.position
                b.position = (origin[0] + (p[0] - origin[0]) * scale[0],
                              origin[1] + (p[1] - origin[1]) * scale[1],
                              origin[2] + (p[2] - origin[2]) * scale[2])

    def _build_arm_chains(self):
        self.arm_chains = {}
        self.arm_info = {}
        for side, (prefix, sign) in SIDES.items():
            root = self.by_name[f"cf_j_arm00_{side}"]
            chain = self._descendants(root)
            self.arm_chains[side] = chain
            self.arm_info[side] = {
                "root": root,
                "pivot": tuple(self.source_bones[root].position),
                "angle": self.angle * sign,
                "prefix": prefix,
            }

    def arm_weight(self, pairs, side):
        chain = self.arm_chains[side]
        return sum(w for b, w in pairs if b in chain)

    def apply_offset(self, pairs, vector):
        """Transform a source morph delta by the face-scale and arm A-pose."""
        # Face morph targets in the game are stored in the same rest space as
        # the base mesh and are then affected by the face bone scales.  Apply
        # the linear part of those skin transforms before the arm A-pose.
        face = getattr(self, "pose_linear", None) or getattr(self, "head_face_linear", {})
        if face:
            scaled = [0.0, 0.0, 0.0]
            total = 0.0
            for bi, w in pairs:
                if w <= 1e-8:
                    continue
                total += w
                a = face.get(bi)
                if a is None:
                    scaled[0] += w * vector[0]
                    scaled[1] += w * vector[1]
                    scaled[2] += w * vector[2]
                elif isinstance(a[0], (tuple, list)):
                    q = _mat3_vec(a, vector)
                    scaled[0] += w * q[0]
                    scaled[1] += w * q[1]
                    scaled[2] += w * q[2]
                else:
                    scaled[0] += w * a[0] * vector[0]
                    scaled[1] += w * a[1] * vector[1]
                    scaled[2] += w * a[2] * vector[2]
            if total > 1e-9:
                vector = (scaled[0] / total, scaled[1] / total, scaled[2] / total)

        out = (0.0, 0.0, 0.0)
        remaining = 1.0
        for side, info in self.arm_info.items():
            w = self.arm_weight(pairs, side)
            if w > 1e-8:
                rotated = _rotate_z(vector, info["angle"])
                out = _add(out, _mul(rotated, w))
                remaining -= w
        out = _add(out, _mul(vector, max(0.0, remaining)))
        return out

    def _apply_apose(self):
        # 1) Move arm-chain vertices.  A vertex influenced by both the shoulder
        # and upper arm gets a proportional blend, avoiding a hard seam.
        for model in self.models:
            for v in model.vertices:
                pairs = v.normalized()
                p = tuple(v.co)
                n = tuple(v.normal)
                p2 = (0.0, 0.0, 0.0)
                n2 = (0.0, 0.0, 0.0)
                remaining = 1.0
                for side, info in self.arm_info.items():
                    w = self.arm_weight(pairs, side)
                    if w <= 1e-8:
                        continue
                    pivot = info["pivot"]
                    rp = _add(_rotate_z(_sub(p, pivot), info["angle"]), pivot)
                    rn = _rotate_z(n, info["angle"])
                    p2 = _add(p2, _mul(rp, w))
                    n2 = _add(n2, _mul(rn, w))
                    remaining -= w
                if remaining > 1e-8:
                    p2 = _add(p2, _mul(p, remaining))
                    n2 = _add(n2, _mul(n, remaining))
                if abs(1.0 - remaining) > 1e-8:
                    v.co = p2
                    length = math.sqrt(sum(x * x for x in n2))
                    v.normal = tuple(x / length for x in n2) if length > 1e-12 else n
        # 2) Move all arm-chain joints/skin bones by the same rigid rotation.
        self.posed_positions = {}
        for name, i in self.by_name.items():
            pos = tuple(self.source_bones[i].position)
            for side, info in self.arm_info.items():
                if i in self.arm_chains[side]:
                    pos = _add(_rotate_z(_sub(pos, info["pivot"]), info["angle"]), info["pivot"])
                    break
            self.posed_positions[name] = pos

    def pos(self, source_name):
        return self.posed_positions[source_name]

    # ------------------------------------------------------------------
    # kept bones and standard specs
    # ------------------------------------------------------------------
    def _build_keep_set(self):
        weighted = set()
        for model in self.models:
            for v in model.vertices:
                for bi, _ in v.normalized():
                    weighted.add(self.source_bones[bi].name)
        keep = set(weighted)
        for name in list(weighted):
            i = self.by_name[name]
            seen = set()
            while 0 <= self.source_bones[i].parent < len(self.source_bones):
                p = self.source_bones[i].parent
                if p in seen or p == i:
                    break
                seen.add(p)
                i = p
                keep.add(self.source_bones[i].name)
        keep |= set(SOURCE_TO_STANDARD)
        self.weighted_source = weighted
        self.keep_source = keep

    def _add(self, name, parent, pos, source=None, **kwargs):
        if name in self.spec_by_name:
            raise ValueError(f"duplicate bone spec: {name}")
        self.spec_by_name[name] = BoneSpec(name, parent, tuple(pos), source=source, **kwargs)

    def _apply_reference_local_axes(self):
        for name, (axis_x, axis_z) in REFERENCE_LOCAL_AXES.items():
            # The primary reference animates the thumb with explicit axes but
            # leaves the four long fingers on their display-derived axes.  Do
            # not import another model's finger rolls for those bones.
            if any(k in name for k in ("人指", "中指", "薬指", "小指")):
                continue
            spec = self.spec_by_name.get(name)
            if spec is not None:
                spec.local_axis_x = axis_x
                spec.local_axis_z = axis_z

    def _build_specs(self):
        self.spec_by_name: dict[str, BoneSpec] = {}
        S = self.scale
        pos = lambda n: tuple(x * S for x in self.pos(n))
        hips = self.pos("cf_j_hips")
        spine1 = self.pos("cf_j_spine01")
        spine2 = self.pos("cf_j_spine02")
        spine3 = self.pos("cf_j_spine03")
        center_y = hips[1] * 0.70

        self._add("全ての親", None, (0, 0, 0))
        self._add("センター", "全ての親", (0, center_y * S, 0))
        self._add("グルーブ", "センター", (0, center_y * 1.03 * S, 0))
        self._add("腰", "グルーブ", (hips[0] * S, hips[1] * S, hips[2] * S))
        # The KK waist weights live on the skin descendants of cf_j_hips and
        # the dropped waist01/02 joints.  Keeping those under 下半身 makes VMD
        # lower-body motion deform the pelvis and legs consistently.
        self._add("下半身", "腰", pos("cf_j_hips"), source="cf_j_hips")
        self._add("上半身", "腰", pos("cf_j_spine01"), source="cf_j_spine01")
        self._add("上半身2", "上半身", pos("cf_j_spine03"), source="cf_j_spine03")
        self._add("首", "上半身2", pos("cf_j_neck"), source="cf_j_neck")
        self._add("頭", "首", pos("cf_j_head"), source="cf_j_head")

        eye_l = self.pos("cf_J_hitomi_tx_L")
        eye_r = self.pos("cf_J_hitomi_tx_R")
        self._add("両目", "頭", ((eye_l[0] + eye_r[0]) * .5 * S, (eye_l[1] + eye_r[1]) * .5 * S, (eye_l[2] + eye_r[2]) * .5 * S),
                  local_axis_x=EYE_LOCAL_AXES["両目"][0], local_axis_z=EYE_LOCAL_AXES["両目"][1])
        self._add("左目", "頭", pos("cf_J_hitomi_tx_L"), source="cf_J_hitomi_tx_L",
                  additional_rotate=("両目", 1.0),
                  local_axis_x=EYE_LOCAL_AXES["左目"][0], local_axis_z=EYE_LOCAL_AXES["左目"][1])
        self._add("右目", "頭", pos("cf_J_hitomi_tx_R"), source="cf_J_hitomi_tx_R",
                  additional_rotate=("両目", 1.0),
                  local_axis_x=EYE_LOCAL_AXES["右目"][0], local_axis_z=EYE_LOCAL_AXES["右目"][1])
        self._add("あご", "頭", pos("cf_J_Chin_Base"), source="cf_J_Chin_Base")
        self._add("舌１", "あご", pos("cf_j_tang_01"), source="cf_j_tang_01")
        self._add("舌２", "舌１", pos("cf_j_tang_02"), source="cf_j_tang_02")
        self._add("舌３", "舌２", pos("cf_j_tang_03"), source="cf_j_tang_03")

        for side, (prefix, sign) in SIDES.items():
            shoulder = self.pos(f"cf_j_shoulder_{side}")
            arm = self.pos(f"cf_j_arm00_{side}")
            elbow = self.pos(f"cf_j_forearm01_{side}")
            wrist = self.pos(f"cf_j_hand_{side}")
            # Arm chain: shoulderP -> shoulder -> shoulderC -> arm -> twist ->
            # elbow -> wrist twist -> wrist.  The helper names are the ones
            # present in normal TDA-style VMDs.
            self._add(f"{prefix}肩P", "上半身2", tuple(x * S for x in shoulder))
            self._add(f"{prefix}肩", f"{prefix}肩P", tuple(x * S for x in shoulder), source=f"cf_j_shoulder_{side}")
            # ShoulderC is at the arm joint and cancels shoulderP again, which
            # is the standard TDA/MMD arrangement.  Without the append rotation
            # VMD tracks for 肩P move the arm twice (in motion data and in the
            # model) and are visibly wrong on many dances.
            self._add(f"{prefix}肩C", f"{prefix}肩", tuple(x * S for x in arm),
                      additional_rotate=(f"{prefix}肩P", -1.0))
            self._add(f"{prefix}腕", f"{prefix}肩C", tuple(x * S for x in arm), source=f"cf_j_arm00_{side}")
            arm_twist_axis = _normalize(_sub(elbow, arm))
            hand_twist_axis = _normalize(_sub(wrist, elbow))
            # Axial pivot positions follow the same reference as ARM_PROFILE.
            # The append percentages below are rotation factors, not positions.
            self._add(f"{prefix}腕捩", f"{prefix}腕", tuple(x * S for x in _lerp(arm, elbow, 0.60)),
                      fixed_axis=arm_twist_axis)
            for i, (fraction, factor) in enumerate(((0.32, 0.25), (0.52, 0.50), (0.72, 0.75)), 1):
                self._add(f"{prefix}腕捩{i}", f"{prefix}腕",
                          tuple(x * S for x in _lerp(arm, elbow, fraction)),
                          additional_rotate=(f"{prefix}腕捩", factor))
            self._add(f"{prefix}ひじ", f"{prefix}腕捩", tuple(x * S for x in elbow), source=f"cf_j_forearm01_{side}")
            self._add(f"{prefix}手捩", f"{prefix}ひじ", tuple(x * S for x in _lerp(elbow, wrist, 0.60)),
                      fixed_axis=hand_twist_axis)
            for i, (fraction, factor) in enumerate(((0.3056, 0.25), (0.5104, 0.50), (0.7152, 0.75)), 1):
                self._add(f"{prefix}手捩{i}", f"{prefix}ひじ",
                          tuple(x * S for x in _lerp(elbow, wrist, fraction)),
                          additional_rotate=(f"{prefix}手捩", factor))
            self._add(f"{prefix}手首", f"{prefix}手捩", tuple(x * S for x in wrist), source=f"cf_j_hand_{side}")
            # Reference models expose 左手先/右手先 as a short tip bone under
            # the wrist; it is used by some VMDs and is the hand's display tip.
            hand_tip = _lerp(wrist, self.pos(f"cf_j_middle01_{side}"), 0.60)
            self._add(f"{prefix}手先", f"{prefix}手首", tuple(x * S for x in hand_tip))

            for kind in FINGER_BASE:
                names = _finger_names(prefix, kind)
                chain = [self.pos(f"cf_j_{kind}{i + 1:02d}_{side}") for i in range(3)]
                self._add(names[0], f"{prefix}手首", tuple(x * S for x in chain[0]),
                          source=f"cf_j_{kind}01_{side}")
                self._add(names[1], names[0], tuple(x * S for x in chain[1]),
                          source=f"cf_j_{kind}02_{side}")
                self._add(names[2], names[1], tuple(x * S for x in chain[2]),
                          source=f"cf_j_{kind}03_{side}")

            thigh = self.pos(f"cf_j_thigh00_{side}")
            knee = self.pos(f"cf_j_leg01_{side}")
            ankle = self.pos(f"cf_j_leg03_{side}")
            toes = self.pos(f"cf_j_toes_{side}")
            # Cancel only the waist's local rotation. The leg still follows
            # 下半身 and the translated hip joint, as in a semi-standard MMD rig.
            self._add(f"腰キャンセル{prefix}", "下半身", tuple(x * S for x in thigh),
                      additional_rotate=("腰", -1.0))
            self._add(f"{prefix}足", f"腰キャンセル{prefix}", tuple(x * S for x in thigh), source=f"cf_j_thigh00_{side}")
            self._add(f"{prefix}ひざ", f"{prefix}足", tuple(x * S for x in knee), source=f"cf_j_leg01_{side}")
            self._add(f"{prefix}足首", f"{prefix}ひざ", tuple(x * S for x in ankle), source=f"cf_j_leg03_{side}")
            self._add(f"{prefix}つま先", f"{prefix}足首", tuple(x * S for x in toes), source=f"cf_j_toes_{side}")
            self._add(f"{prefix}足IK親", "全ての親", (ankle[0] * S, 0.0, ankle[2] * S))
            self._add(f"{prefix}足ＩＫ", f"{prefix}足IK親", tuple(x * S for x in ankle), is_ik=True,
                      ik_target=f"{prefix}足首", ik_loop=200, ik_angle=2.0,
                      ik_links=[(f"{prefix}ひざ", KNEE_MIN, KNEE_MAX), (f"{prefix}足", None, None)])
            toe_control = _toe_ik_position(thigh, knee, ankle, toes)
            # Match the reference's three passes for the single-link toe IK.
            self._add(f"{prefix}つま先ＩＫ", f"{prefix}足ＩＫ", _mul(toe_control, S), is_ik=True,
                      ik_target=f"{prefix}つま先", ik_loop=3, ik_angle=4.0,
                      ik_links=[(f"{prefix}足首", None, None)])

        # Preserve skirt/accessory chains selected above.  Other cf_* skin,
        # face helper and accessory junk bones are still dropped and their
        # weights are folded into the nearest standard ancestor.
        # Accessory hair is part of extra_selected_bones as well.
        self.extra_source_to_final = {}
        # Chests are handled separately below so their final names follow the
        # reference MMD naming (左胸 / 右胸) with KK's three segments numbered.
        self._add_chest_bones(S)
        for src_i in sorted(getattr(self, "extra_selected_bones", set())):
            src = self.source_bones[src_i]
            name = src.name
            if name in self.spec_by_name:
                self.extra_source_to_final[name] = name
                continue
            parent_name = None
            parent_i = src.parent
            seen = set()
            while 0 <= parent_i < len(self.source_bones) and parent_i not in seen:
                seen.add(parent_i)
                pn = self.source_bones[parent_i].name
                if pn in self.extra_selected_names:
                    parent_name = pn
                    break
                if pn in SOURCE_TO_STANDARD:
                    parent_name = SOURCE_TO_STANDARD[pn]
                    break
                if pn in self.spec_by_name:
                    parent_name = pn
                    break
                parent_i = self.source_bones[parent_i].parent
            if parent_name is None:
                parent_name = "頭"
            self._add(name, parent_name, tuple(x * S for x in self.pos(name)), source=name)
            self.extra_source_to_final[name] = name
        self.accessory_hair_extra_start = len(self.spec_by_name) - len(self.extra_source_to_final)

    def _add_chest_bones(self, scale):
        """Preserve KK's three-segment chest as reference-named MMD bones.

        The reference MMD model uses 左胸/左胸先 (and right-hand equivalents).
        KK has three chest segments, so the final bones are 左胸01..03 and
        right-hand counterparts, plus 左胸先/右胸先 for the nipple tip.  The
        actual skin weights live on cf_s_bust01..03, not on cf_j_bust; both
        are remapped to the preserved segment bones.
        """
        self.chest_source_to_final = {}
        self.chest_final_names = []
        for side, (prefix, _sign) in SIDES.items():
            parent = "上半身2"
            for segment in (1, 2, 3):
                control = f"cf_j_bust0{segment}_{side}"
                weight_source = f"cf_s_bust0{segment}_{side}"
                if control not in self.by_name and weight_source not in self.by_name:
                    continue
                final = f"{prefix}胸0{segment}"
                if control in self.by_name:
                    self._add(final, parent,
                              tuple(x * scale for x in self.pos(control)),
                              source=control)
                elif final not in self.spec_by_name:
                    # Keep the chain valid even if only the weighted helper
                    # exists in a source export.
                    self._add(final, parent,
                              tuple(x * scale for x in self.pos(weight_source)),
                              source=weight_source)
                parent = final
                self.chest_final_names.append(final)
                for src in (control, weight_source,
                            f"cf_j_bust0{segment}_{side}_01"):
                    if src in self.by_name:
                        self.chest_source_to_final[src] = final

            tip_control = f"cf_j_bnip02_{side}"
            if tip_control in self.by_name:
                final = f"{prefix}胸先"
                self._add(final, parent,
                          tuple(x * scale for x in self.pos(tip_control)),
                          source=tip_control)
                self.chest_final_names.append(final)
                for src in (
                    tip_control, f"cf_j_bnip02root_{side}",
                    f"cf_s_bnip01_{side}", f"cf_s_bnip015_{side}",
                    f"cf_s_bnip025_{side}", f"cf_s_bnip02_{side}",
                    f"cf_s_bnipacc_{side}", f"cf_d_bnip01_{side}",
                ):
                    if src in self.by_name:
                        self.chest_source_to_final[src] = final
        self.extra_source_to_final.update(self.chest_source_to_final)

    # ------------------------------------------------------------------
    # final bone ordering and source index maps
    # ------------------------------------------------------------------
    def _build_bones(self):
        ordered = []
        state = {}

        def visit(name):
            st = state.get(name, 0)
            if st == 2:
                return
            if st == 1:
                raise ValueError(f"cycle in bone hierarchy at {name}")
            state[name] = 1
            spec = self.spec_by_name[name]
            if spec.parent is not None:
                if spec.parent not in self.spec_by_name:
                    raise ValueError(f"missing parent bone {spec.parent} for {name}")
                visit(spec.parent)
            state[name] = 2
            ordered.append(name)

        for name in self.spec_by_name:
            visit(name)
        self.ordered_names = ordered
        self.final_index = {name: i for i, name in enumerate(ordered)}

        self.bones = []
        for name in ordered:
            spec = self.spec_by_name[name]
            b = pmx.Bone()
            b.name = name
            b.name_en = ""
            b.position = spec.position
            b.parent = -1 if spec.parent is None else self.final_index[spec.parent]
            b.display_connection = (0.0, 0.0, 0.0)
            if spec.local_axis_x is not None and spec.local_axis_z is not None:
                b.local_axis_x = spec.local_axis_x
                b.local_axis_z = spec.local_axis_z
            if spec.fixed_axis is not None:
                b.axis = spec.fixed_axis
            if spec.additional_rotate is not None:
                target, factor = spec.additional_rotate
                b.has_additional_rotate = True
                b.additional_transform = (self.final_index[target], factor)
            if spec.is_ik:
                b.is_ik = True
                b.ik_target = self.final_index[spec.ik_target]
                b.ik_loop = spec.ik_loop
                b.ik_angle = spec.ik_angle
                for target, lo, hi in spec.ik_links:
                    link = pmx.IKLink(self.final_index[target])
                    if lo is not None and hi is not None:
                        link.minimum_angle = lo
                        link.maximum_angle = hi
                    b.ik_links.append(link)
            self.bones.append(b)

    def _build_source_maps(self):
        own = {**SOURCE_TO_STANDARD, **self.extra_source_to_final}
        self.source_to_final = {name: self.final_index[final] for name, final in own.items()}
        # For every source bone, including dropped helper joints, find the
        # nearest mapped ancestor.  Only such dropped bones can still carry
        # weights (waist01/02 in particular), and this keeps their weights valid.
        self.weight_target = {}
        for b in self.source_bones:
            if b.name in self.source_to_final:
                self.weight_target[b.name] = self.source_to_final[b.name]
                continue
            p = b.parent
            target = self.final_index["全ての親"]
            seen = 0
            while 0 <= p < len(self.source_bones) and seen < len(self.source_bones):
                pn = self.source_bones[p].name
                if pn in self.source_to_final:
                    target = self.source_to_final[pn]
                    break
                p = self.source_bones[p].parent
                seen += 1
            self.weight_target[b.name] = target

        # Collect each KKBP skin ring on one joint first. Splitting rings
        # into helpers here would consume BDEF4 slots before we know the
        # vertex's position and could discard shoulder or finger weights.
        for side, (prefix, _sign) in SIDES.items():
            for ring in ("arm01", "arm02", "arm03"):
                self.weight_target[f"cf_s_{ring}_{side}"] = self.final_index[prefix + "腕"]
            for ring in ("forearm01", "forearm02"):
                self.weight_target[f"cf_s_{ring}_{side}"] = self.final_index[prefix + "ひじ"]
            self.weight_target[f"cf_s_wrist_{side}"] = self.final_index[prefix + "手首"]

    # ------------------------------------------------------------------
    # cleanup / bone display
    # ------------------------------------------------------------------
    def _prune_unused(self):
        """Drop every non-standard extra bone that has no actual vertex weight.

        KKBP carries long cf_d_* -> cf_s_* skin chains around the true MMD
        joints.  After the arm weights are moved to twist helpers many of those
        skin bones become empty, and the source also contains helper chains
        whose only purpose was authoring convenience.  Keep every standard /
        control / IK / append bone, keep extras that really deform vertices,
        and reparent weighted extras directly to their nearest surviving
        ancestor.  This is safe because the removed bones are never animated
        by VMD and carry no weights.
        """
        weighted: set[int] = set()
        for model in self.models:
            for v in model.vertices:
                for bi, _ in self.final_vertex(v).normalized():
                    weighted.add(bi)

        old_bones = self.bones
        # No source extras are generated anymore, so this is normally a no-op
        # kept as a safety net for optional/duplicate bones.
        extras_old = {self.final_index[n] for n in self.extra_source_to_final.values()
                      if n in self.final_index}
        # Keep the complete hair/skirt/accessory chains, including unweighted
        # helper joints, so animating them does not break at a removed parent.
        hair_keep = {self.final_index[n] for n in self.accessory_hair_names
                     if n in self.final_index}
        extra_keep = {self.final_index[n] for n in self.extra_source_to_final.values()
                      if n in self.final_index}
        removable = extras_old - weighted - hair_keep - extra_keep
        keep = set(range(len(old_bones))) - removable

        old_to_new: dict[int, int] = {}
        new_bones: list[pmx.Bone] = []
        origins: list[int] = []
        for old_i, b in enumerate(old_bones):
            if old_i not in keep:
                continue
            p = b.parent
            while p >= 0 and p not in keep:
                p = old_bones[p].parent
            nb = copy.deepcopy(b)
            nb.parent = old_to_new[p] if p >= 0 else -1
            nb.display_connection = (0.0, 0.0, 0.0)
            old_to_new[old_i] = len(new_bones)
            new_bones.append(nb)
            origins.append(old_i)

        def nearest_kept(old_index: int) -> int:
            p = old_index
            while p >= 0 and p not in keep:
                p = old_bones[p].parent
            return old_to_new[p] if p >= 0 else 0

        for new_i, old_i in enumerate(origins):
            nb, ob = new_bones[new_i], old_bones[old_i]
            if ob.additional_transform is not None:
                nb.additional_transform = (nearest_kept(ob.additional_transform[0]),
                                           ob.additional_transform[1])
            if ob.is_ik:
                nb.ik_target = nearest_kept(ob.ik_target)
                for link in nb.ik_links:
                    link.target = nearest_kept(link.target)
            if isinstance(ob.display_connection, int):
                nb.display_connection = (nearest_kept(ob.display_connection)
                                         if ob.display_connection >= 0 else -1)

        self.pruned_bone_count = len(old_bones) - len(new_bones)
        self.bones = new_bones
        self.ordered_names = [b.name for b in new_bones]
        self.final_index = {b.name: i for i, b in enumerate(new_bones)}
        self.source_to_final = {name: nearest_kept(i) for name, i in self.source_to_final.items()}
        self.weight_target = {name: nearest_kept(i) for name, i in self.weight_target.items()}

    def _set_display_connections(self):
        """Copy the display/tail setup of the supplied standard PMX model.

        PMX stores a bone's drawn tip as ``displayConnection`` (a bone index or
        an offset vector); MMD also derives the bone's local Y axis from it.
        The reference model is a working MMD product, so its exact directions
        are used here.  A handful of helper pivots intentionally use -1 (no
        display) in that reference (肩P/肩C, 腕捩/手捩 and their helpers,
        腰キャンセル, つま先); matching that is important for VMD rotation axes.
        Only あご/舌 are missing from the reference, where a local fallback is
        used.
        """
        children: dict[int, list[int]] = defaultdict(list)
        for i, b in enumerate(self.bones):
            if b.parent >= 0:
                children[b.parent].append(i)

        # A removed object may have defined its parent's local Y axis. Keep
        # that direction as a bounded PMX offset if it was the first viable
        # child. A surviving child earlier in source order still takes priority.
        omitted_tips = {}
        for name in self.skipped_clothing_objects:
            source_idx = self.by_name[name]
            parent = self.source_bones[source_idx].parent
            if not 0 <= parent < len(self.source_bones):
                continue
            carrier = self.source_bones[parent].name
            if carrier not in self.extra_selected_names:
                continue
            offset = _mul(_sub(self.pos(name), self.pos(carrier)), self.scale)
            length = math.hypot(*offset)
            if length > 1e-5:
                omitted_tips.setdefault(carrier, (source_idx, _mul(offset, min(1., 1.5 / length))))

        display_scale = (self.pos("cf_j_head")[1] * self.scale) / REFERENCE_HEAD_Y

        def can_point_to(idx: int, target: int) -> bool:
            if not (0 <= target < len(self.bones)) or target == idx:
                return False
            a, b = self.bones[idx].position, self.bones[target].position
            return math.dist(a, b) > 1e-5

        for b in self.bones:
            idx = self.final_index[b.name]
            info = REFERENCE_DISPLAY.get(b.name)
            if info is not None:
                kind = info[0]
                if kind == "none":
                    b.display_connection = -1
                    continue
                if kind == "bone":
                    target = self.final_index.get(info[1])
                    if target is not None and can_point_to(idx, target):
                        b.display_connection = target
                        continue
                elif kind == "vec":
                    nx, ny, nz, ref_len = info[1:]
                    length = ref_len * display_scale
                    b.display_connection = (nx * length, ny * length, nz * length)
                    continue
                # Unknown/missing target: fall through to the local fallback.

            # Local fallback for bones absent from the reference (あご/舌).
            nonzero_children = [c for c in children.get(idx, []) if can_point_to(idx, c)]
            if b.name in omitted_tips:
                source_idx, offset = omitted_tips[b.name]
                if not nonzero_children or source_idx < self.by_name.get(self.bones[nonzero_children[0]].name, -1):
                    b.display_connection = offset
                    continue
            if nonzero_children:
                b.display_connection = nonzero_children[0]
                continue
            if b.parent >= 0:
                pb = self.bones[b.parent].position
                d = (b.position[0] - pb[0], b.position[1] - pb[1], b.position[2] - pb[2])
                length = math.sqrt(sum(x * x for x in d))
                if length > 1e-6:
                    L = max(0.08, min(length * 0.6, 1.5))
                    b.display_connection = (d[0] / length * L, d[1] / length * L, d[2] / length * L)
                    continue
            b.display_connection = (0.0, 0.25, 0.0)

    def _build_arm_profile_data(self):
        self.arm_profile_data = []
        for prefix in ("左", "右"):
            names = [prefix + x for x in (
                "腕", "腕捩", "腕捩1", "腕捩2", "腕捩3", "ひじ",
                "手捩", "手捩1", "手捩2", "手捩3", "手首")]
            chain = {self.final_index[n] for n in names if n in self.final_index}
            arm = self.bones[self.final_index[prefix + "腕"]].position
            elbow = self.bones[self.final_index[prefix + "ひじ"]].position
            wrist = self.bones[self.final_index[prefix + "手首"]].position
            self.arm_profile_data.append((prefix, chain, arm, elbow, wrist))

    @staticmethod
    def _arm_profile_at(t, prefix):
        i = min(max(bisect_right(ARM_STATIONS, t), 1), len(ARM_PROFILE) - 1)
        t0, a = ARM_PROFILE[i - 1]
        t1, b = ARM_PROFILE[i]
        f = max(0.0, min(1.0, (t - t0) / (t1 - t0)))
        return {prefix + k: a.get(k, 0.0) * (1.0 - f) + b.get(k, 0.0) * f
                for k in a | b}

    @staticmethod
    def _project_segment(p, a, c):
        v = _sub(c, a)
        w = _sub(p, a)
        length_sq = sum(x * x for x in v)
        if length_sq <= 1e-12:
            return 0.0, sum(x * x for x in w)
        t = sum(x * y for x, y in zip(w, v)) / length_sq
        # Pick the nearest finite segment but let the curve taper beyond
        # the wrist, instead of giving the entire hand the last cuff weight.
        bounded = max(0.0, min(1.0, t))
        return t, sum((x - y * bounded) ** 2 for x, y in zip(w, v))

    def _apply_arm_profile(self, co, top, wrist_source):
        for prefix, chain, arm, elbow, wrist in self.arm_profile_data:
            chain_total = sum(w for bi, w in top if bi in chain)
            if chain_total < 0.5:
                continue
            # Pure hand/finger bindings must stay on the hand even if a
            # thumb or an accessory projects back over the forearm.
            hand = self.final_index[prefix + "手首"]
            if wrist_source[prefix] <= 0.01 and not any(
                    bi in chain and bi != hand for bi, _ in top):
                continue
            t1, d1 = self._project_segment(co, arm, elbow)
            t2, d2 = self._project_segment(co, elbow, wrist)
            t = min(1.0, t1) if d1 <= d2 else 1.0 + max(0.0, t2)
            # On the reference the back of the elbow (+Z) stays with the
            # upper arm longer than the inside of the bend. Fade the offset
            # out on both sides and bound it for loose sleeves.
            distance = abs(t - 1.020)
            if distance < .085:
                depth = (co[2] - elbow[2]) / max(math.dist(elbow, wrist), 1e-6)
                shift = max(-.018, min(.030, (.07 - depth) * .20))
                t += shift * min(1.0, (.085 - distance) / .060)
            profile = self._arm_profile_at(t, prefix)
            # Reserve BDEF4 slots for all non-arm influences. Renormalize
            # only the part of the arm profile that fits the remaining slots.
            other = [(bi, w) for bi, w in top if bi not in chain]
            arm_weights = [(self.final_index[name], f) for name, f in profile.items()
                           if f * chain_total > 1e-5]
            arm_weights.sort(key=lambda pair: -pair[1])
            arm_weights = arm_weights[:4 - len(other)]
            total = sum(f for _, f in arm_weights)
            other.extend((bi, chain_total * f / total) for bi, f in arm_weights)
            return sorted(other, key=lambda pair: -pair[1])
        return top

    # ------------------------------------------------------------------
    # vertices / weights
    # ------------------------------------------------------------------
    def final_vertex(self, v: pmx.Vertex) -> pmx.Vertex:
        """Return a scaled, weight-remapped copy of an already A-posed vertex."""
        nv = pmx.Vertex()
        nv.co = tuple(x * self.scale for x in v.co)
        nv.normal = tuple(v.normal)
        nv.uv = tuple(v.uv)
        nv.additional_uvs = list(v.additional_uvs)
        nv.edge_scale = v.edge_scale
        pairs = defaultdict(float)
        wrist_source = {"左": 0.0, "右": 0.0}
        for src_i, w in v.normalized():
            if w <= 1e-8:
                continue
            name = self.source_bones[src_i].name
            if name in ("cf_s_wrist_L", "cf_s_wrist_R"):
                wrist_source["左" if name.endswith("L") else "右"] += w
            target = self.weight_target.get(name, self.final_index["全ての親"])
            pairs[target] += w
        # Each of the four source slots maps to exactly one target until
        # the profile redistributes the arm portion.
        top = sorted(pairs.items(), key=lambda kv: -kv[1])
        total = sum(w for _, w in top)
        if not top or total <= 1e-9:
            top = [(self.final_index["全ての親"], 1.0)]
            total = 1.0
        # Remove tiny influences and renormalize.
        top = [(b, w / total) for b, w in top if w / total > 1e-5]
        total = sum(w for _, w in top)
        top = [(b, w / total) for b, w in top]
        top = self._apply_arm_profile(nv.co, top, wrist_source)
        nv.bones = [top[0][0], 0, 0, 0]
        nv.weights = [1.0, 0.0, 0.0, 0.0]
        if len(top) == 1:
            nv.weight_type = 0
        elif len(top) == 2:
            nv.weight_type = 1
            nv.bones = [top[0][0], top[1][0], 0, 0]
            nv.weights = [top[0][1], top[1][1], 0.0, 0.0]
        else:
            nv.weight_type = 2
            nv.bones = [b for b, _ in top] + [0] * (4 - len(top))
            nv.weights = [w for _, w in top] + [0.0] * (4 - len(top))
        return nv

    # ------------------------------------------------------------------
    # validation helpers
    # ------------------------------------------------------------------
    def missing_required(self):
        names = set(self.final_index)
        return sorted(REQUIRED_VMD_BONES - names)

    def summary(self):
        return {
            "a_pose_degrees": round(math.degrees(self.angle), 3),
            "scale": self.scale,
            "source_bones": len(self.source_bones),
            "final_bones": len(self.bones),
            "weighted_source_bones": len(self.weighted_source),
            "preserve_extras": self.preserve_extras,
            "skipped_clothing_objects": self.skipped_clothing_objects,
            "preserved_extra_bones": len(self.extra_selected_names),
            "preserved_skirt_bones": sum(1 for n in self.extra_selected_names
                                          if n.startswith("cf_j_sk_")),
            "preserved_accessory_bones": sum(
                1 for n in self.extra_selected_names
                if is_accessory_bone(self.source_bones, self.by_name[n])),
            "preserved_chest_bones": len(getattr(self, "chest_final_names", [])),
            "chest_bones": list(getattr(self, "chest_final_names", [])),
            "missing_required_vmd_bones": self.missing_required(),
        }
