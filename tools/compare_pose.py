import bpy, sys, math
argv = sys.argv[sys.argv.index('--') + 1:]
blend, frame = argv[0], int(argv[1])
bpy.ops.wm.open_mainfile(filepath=blend)
bpy.context.scene.frame_set(frame)
bpy.context.view_layer.update()
arm = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
print('ARMATURE', arm.name, 'scale', tuple(arm.scale), 'loc', tuple(arm.location))
names = ['センター','腰','下半身','上半身','上半身2','首','頭','左肩P','左肩','左肩C','左腕','左腕捩','左ひじ','左手捩','左手首','右肩P','右肩','右肩C','右腕','右腕捩','右ひじ','右手捩','右手首','左足','左ひざ','左足首','右足','右ひざ','右足首']
for n in names:
    pb = arm.pose.bones.get(n)
    if pb:
        m = arm.matrix_world @ pb.matrix
        h = arm.matrix_world @ pb.head
        print(n, 'head', tuple(round(x,4) for x in h), 'rotmode', pb.rotation_mode,
              'dir', tuple(round(x,3) for x in (arm.matrix_world @ pb.tail - h).normalized()))
# arm angles at shoulder->elbow and elbow->wrist
def get(n):
    pb = arm.pose.bones.get(n)
    return (arm.matrix_world @ pb.head) if pb else None
for side in ['左','右']:
    s, e, w = get(side+'腕'), get(side+'ひじ'), get(side+'手首')
    if s and e and w:
        v1 = e - s; v2 = w - e
        print(side, 'shoulder', tuple(round(x,3) for x in s), 'upper_len', round(v1.length,3), 'fore_len', round(v2.length,3),
              'upper_dir', tuple(round(x,3) for x in v1.normalized()))
