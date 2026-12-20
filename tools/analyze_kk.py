from __future__ import annotations
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx

root = Path(r'E:\kk\Koikatu\Export_PMX\20261219043046_春野千佳')
base = pmx.load(root / 'model.pmx')
outfit = pmx.load(root / 'Outfit 00' / 'model.pmx')
print('base bones', len(base.bones), 'outfit bones', len(outfit.bones))
same = [a.name == b.name for a, b in zip(base.bones, outfit.bones)]
print('bone names identical', all(same), 'parents identical', all(a.parent == b.parent for a, b in zip(base.bones, outfit.bones)))

infl = defaultdict(float)
count = Counter()
maxw = 0
for model in (base, outfit):
    for v in model.vertices:
        pairs = v.normalized()
        maxw = max(maxw, len(pairs))
        for b, w in pairs:
            infl[base.bones[b].name] += w
            count[base.bones[b].name] += 1

print('weight type', Counter(v.weight_type for m in (base, outfit) for v in m.vertices), 'max influences', maxw)
print('bones with weights', len(infl))
for name, total in sorted(infl.items(), key=lambda kv: -kv[1])[:180]:
    print(f'{name:45s} total={total:10.2f} n={count[name]}')

print('\nroot chain:')
for n in ['BodyTop', 'p_cf_body_bone', 'cf_t_root', 'cf_j_root', 'cf_n_height', 'cf_j_hips', 'cf_j_waist01', 'cf_j_waist02', 'cf_j_spine01', 'cf_j_spine02', 'cf_j_spine03', 'cf_j_neck', 'cf_j_head']:
    b = next((b for b in base.bones if b.name == n), None)
    if b:
        print(n, 'parent', base.bones[b.parent].name, 'pos', b.position)

print('\neye chain:')
for n in ['cf_J_N_FaceRoot', 'cf_J_FaceRoot', 'cf_J_Eye_tz', 'cf_J_Eye_txdam_L', 'cf_J_Eye_tx_L', 'cf_J_Eye_rz_L', 'cf_J_hitomi_tx_L', 'cf_J_Eye_rz_R', 'cf_J_hitomi_tx_R', 'EyeTargetL', 'EyeTargetR', 'cf_J_Mayu_ty']:
    b = next((b for b in base.bones if b.name == n), None)
    if b:
        print(n, 'parent', base.bones[b.parent].name, 'pos', tuple(round(x, 3) for x in b.position), 'weights', round(infl.get(n, 0), 2))

print('\nmorph groups/suffixes:')
groups = defaultdict(list)
for mo in base.morphs:
    if '.' not in mo.name:
        print('odd', mo.name)
        continue
    grp, rest = mo.name.split('.', 1)
    suffix = rest.split('_', 1)[1] if '_' in rest else rest
    groups[grp].append(suffix)
for grp, suffixes in groups.items():
    print(grp, len(suffixes), sorted(set(suffixes))[:12])
print('\nall unique suffixes:', sorted({s for v in groups.values() for s in v}))

print('\nmorph magnitude by group/suffix:')
for target in ['def_cl', 'egao_cl', 'winkl_op', 'gyu_cl', 'kanasi_op', 'ikari_op', 'egao_op', 'a_l_op', 'n_l_cl', 'niko_cl', 'neko_cl', 'san_op', 'ikari_cl', 'def_op', 'oko_op', 'koma_op', 'odoro_op', 'rakutan_op', 'huan_op', 'doya_op', 'sinken_op']:
    vals = []
    for mo in base.morphs:
        if '.' in mo.name:
            grp, rest = mo.name.split('.', 1)
            suffix = rest.split('_', 1)[1] if '_' in rest else rest
            if suffix == target:
                s = sum(sum(x * x for x in o.offset) ** 0.5 for o in mo.offsets)
                nz = sum(1 for o in mo.offsets if max(abs(x) for x in o.offset) > 1e-6)
                vals.append((grp, round(s, 4), nz, len(mo.offsets)))
    print(target, vals)
