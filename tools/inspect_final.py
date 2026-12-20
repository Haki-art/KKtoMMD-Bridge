import sys, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx

path = sys.argv[1] if len(sys.argv) > 1 else r'C:\Users\26407\Documents\deepseek-harness\default-workspace\kktopmx\tests\out_v1\model.pmx'
m = pmx.load(path)
names = {b.name: i for i, b in enumerate(m.bones)}
for n in ['全ての親','センター','グルーブ','腰','下半身','上半身','上半身1','上半身2','首','頭','両目','左目','右目','あご','左肩P','左肩','左肩C','左腕','左腕捩','左ひじ','左手捩','左手首','左親指０','左人指１','左足','左ひざ','左足首','左足底','左つま先','左足IK親','左足ＩＫ','左つま先ＩＫ','腰キャンセル左']:
    b = m.bones[names[n]]
    parent = m.bones[b.parent].name if b.parent >= 0 else '-'
    target = m.bones[b.ik_target].name if b.is_ik else ''
    links = [m.bones[x.target].name for x in b.ik_links]
    print(f'{n:12s} idx={names[n]:3d} parent={parent:10s} pos={tuple(round(x,3) for x in b.position)} IK={b.is_ik} target={target} links={links}')
for side in ['左', '右']:
    a = m.bones[names[side + '腕']].position
    e = m.bones[names[side + 'ひじ']].position
    ang = math.degrees(math.atan2(e[1] - a[1], e[0] - a[0]))
    print(side, 'arm angle', round(ang, 2), 'len upper', round(math.dist(a, e), 2))
bad = [(i, b.name, b.parent) for i, b in enumerate(m.bones) if b.parent < -1 or b.parent >= len(m.bones)]
print('bad parents', bad[:10])
for d in m.display:
    print('display', d.name, len(d.items))
print('bone count', len(m.bones), 'morphs', [x.name for x in m.morphs])
