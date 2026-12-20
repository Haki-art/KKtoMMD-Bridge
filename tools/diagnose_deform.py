import bpy, sys, math
from collections import Counter, defaultdict
from mathutils import Vector

path = sys.argv[sys.argv.index('--') + 1]
frame = int(sys.argv[sys.argv.index('--') + 2])
bpy.ops.wm.open_mainfile(filepath=path)
ob = next(o for o in bpy.context.scene.objects if o.type == 'MESH')
arm = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
me = ob.data
bpy.context.scene.frame_set(frame)
deps = bpy.context.evaluated_depsgraph_get()
eval_ob = ob.evaluated_get(deps)
eval_me = eval_ob.to_mesh()
# shape key values
if me.shape_keys:
    print('shapekeys', {k.name: round(k.value, 3) for k in me.shape_keys.key_blocks if abs(k.value) > 1e-4})
# vertex group names
print('vgroups', [g.name for g in ob.vertex_groups])
# rest coords
rest = [v.co.copy() for v in me.vertices]
pose = [v.co.copy() for v in eval_me.vertices]
# stretch per polygon
records = []
for p in me.polygons:
    vs = list(p.vertices)
    rest_len = max((rest[vs[i]] - rest[vs[(i + 1) % len(vs)]]).length for i in range(len(vs)))
    pose_len = max((pose[vs[i]] - pose[vs[(i + 1) % len(vs)]]).length for i in range(len(vs)))
    if rest_len > 1e-6 and pose_len > max(0.04, rest_len * 4.0):
        records.append((pose_len / rest_len, pose_len, rest_len, p.index, p.material_index, vs))
records.sort(reverse=True)
print('stretched polygons', len(records))
matnames = [m.name if m else '?' for m in me.materials]
for rec in records[:40]:
    ratio, plen, rlen, pi, mi, vs = rec
    vg = []
    for vi in vs:
        gs = [(ob.vertex_groups[g.group].name, round(g.weight, 3)) for g in me.vertices[vi].groups]
        gs.sort(key=lambda x: -x[1])
        vg.append((vi, gs[:4]))
    print('POLY', pi, 'mat', matnames[mi], 'ratio', round(ratio, 1), 'posed', round(plen, 3), 'rest', round(rlen, 4), 'verts', vg)
# group by material
print('by material', Counter(matnames[r[4]] for r in records).most_common(20))
# check bone parents
for n in ['cf_s_shoulder02_L', 'cf_s_arm01_L', 'cf_s_arm02_L', 'cf_s_arm03_L', 'cf_s_forearm01_L', 'cf_s_forearm02_L', 'cf_s_hand_L', 'cf_s_waist01', 'cf_s_waist02', 'cf_s_spine01']:
    b = arm.data.bones.get(n)
    if b:
        chain = []
        x = b
        while x:
            chain.append(x.name)
            x = x.parent
        print('CHAIN', n, ' <- '.join(chain[:8]))
eval_ob.to_mesh_clear()
