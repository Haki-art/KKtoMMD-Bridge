import bpy, sys, json, math
from pathlib import Path
addons = Path(bpy.utils.user_resource('SCRIPTS')) / 'addons'
if str(addons) not in sys.path:
    sys.path.insert(0, str(addons))
from mmd_tools.core import pmx
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from kktommdbridge import pmx as ourpmx

ref_path = r'D:\改装\崩坏三\希娜\崩坏3 2.0—希娜狄雅4.0_by_神帝宇_6726dfe143c5c9aebce451ae5f61c71a (1)\崩坏3 2.0—希娜狄雅4.0\希娜狄雅3.0.pmx'
our = ourpmx.load(root / 'tests' / 'out_v9' / 'model.pmx')
our_names = [b.name for b in our.bones]
ref = pmx.load(ref_path)
ref_by_name = {b.name: b for b in ref.bones}
result = {}
for name in our_names:
    b = ref_by_name.get(name)
    if b is None:
        result[name] = None
        continue
    dc = b.displayConnection
    if isinstance(dc, int):
        if dc >= 0 and dc < len(ref.bones):
            result[name] = ('bone', ref.bones[dc].name)
        else:
            result[name] = ('none',)
    else:
        vec = tuple(float(x) for x in dc)
        length = math.sqrt(sum(x*x for x in vec))
        if length < 1e-8:
            result[name] = ('none',)
        else:
            result[name] = ('vec', tuple(round(x/length, 6) for x in vec), round(length, 4))
out = root / 'tests' / 'ref_display_for_our.json'
out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('WROTE', out)
for k, v in result.items():
    print(k, '=>', v)
