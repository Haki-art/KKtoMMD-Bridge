import bpy, sys
from pathlib import Path
addons = Path(bpy.utils.user_resource('SCRIPTS')) / 'addons'
if str(addons) not in sys.path:
    sys.path.insert(0, str(addons))
from mmd_tools.core import pmx
path = r'C:\Users\26407\Documents\deepseek-harness\default-workspace\kktopmx\tests\refs\miku\TDA Ocean Pianist Miku\Miku.pmx'
m = pmx.load(path)
for b in m.bones:
    if any(s in b.name for s in ['腕捩', '手捩', '肩P', '肩C']):
        print(b.name, 'parent', m.bones[b.parent].name if b.parent >= 0 else None,
              'pos', tuple(round(x, 3) for x in b.location),
              'addRot', b.hasAdditionalRotate, 'addLoc', b.hasAdditionalLocation,
              'add', b.additionalTransform,
              'flags', (b.isRotatable, b.isMovable, b.isIK))
