import bpy, sys
from pathlib import Path
from collections import Counter
addons = Path(bpy.utils.user_resource('SCRIPTS')) / 'addons'
if str(addons) not in sys.path:
    sys.path.insert(0, str(addons))
from mmd_tools.core import pmx
m = pmx.load(r'C:\Users\26407\Documents\deepseek-harness\default-workspace\kktopmx\tests\refs\miku\TDA Ocean Pianist Miku\Miku.pmx')
weights = Counter()
for v in m.vertices:
    pairs = v.normalized() if hasattr(v, 'normalized') else []
# MMD Tools BoneWeight
for v in m.vertices:
    bw = v.weight
    if bw.type == 0:
        pairs = [(bw.bones[0], 1.0)]
    elif bw.type == 1:
        pairs = [(bw.bones[0], bw.weights[0]), (bw.bones[1], 1.0 - bw.weights[0])]
    elif bw.type == 3:
        pairs = [(bw.bones[0], bw.weights.weight), (bw.bones[1], 1.0 - bw.weights.weight)]
    else:
        pairs = list(zip(bw.bones, bw.weights))
    for bi, w in pairs:
        if 0 <= bi < len(m.bones):
            weights[m.bones[bi].name] += w
for n in ['左肩P','左肩','左肩C','左腕','左腕捩','左腕捩1','左腕捩2','左腕捩3','左ひじ','左手捩','左手捩1','左手捩2','左手捩3','左手首']:
    b = next((b for b in m.bones if b.name == n), None)
    if b:
        print(n, 'layer', b.transform_order, 'parent', m.bones[b.parent].name if b.parent >= 0 else None,
              'pos', tuple(round(x, 3) for x in b.location),
              'add', b.additionalTransform, 'rot', b.hasAdditionalRotate,
              'weights', round(weights.get(n, 0), 2))
