import bpy, sys
from pathlib import Path
addons = Path(bpy.utils.user_resource('SCRIPTS')) / 'addons'
if str(addons) not in sys.path:
    sys.path.insert(0, str(addons))
from mmd_tools.core import pmx
m = pmx.load(r'C:\Users\26407\Documents\deepseek-harness\default-workspace\project\tests\refs\miku\TDA Ocean Pianist Miku\Miku.pmx')
names = ['全ての親','センター','グルーブ','腰','上半身','上半身2','下半身','首','頭','左肩P','左肩','左肩C','左腕','左腕捩','左腕捩1','左ひじ','左手捩','左手首','左足','左ひざ','左足首','左つま先','左足IK親','左足ＩＫ','左つま先ＩＫ','両目','左目','右目','左親指０','左人指３']
for n in names:
    b = next((b for b in m.bones if b.name == n), None)
    if not b:
        continue
    dc = b.displayConnection
    if isinstance(dc, int):
        dc2 = m.bones[dc].name if 0 <= dc < len(m.bones) else dc
    else:
        dc2 = tuple(round(x, 4) for x in dc)
    print(n, '->', dc2)
