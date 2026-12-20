import bpy, sys
path = sys.argv[sys.argv.index('--') + 1]
bpy.ops.wm.open_mainfile(filepath=path)
print('actions', [(a.name, len(a.fcurves), tuple(a.frame_range)) for a in bpy.data.actions])
for ob in bpy.context.scene.objects:
    print('obj', ob.name, ob.type)
    if ob.type == 'MESH' and ob.data.shape_keys:
        sk = ob.data.shape_keys
        print(' shape keys', len(sk.key_blocks), [k.name for k in sk.key_blocks][:40])
        ad = sk.animation_data
        print(' sk animation', ad.action.name if ad and ad.action else None, 'nla', [(t.name, [(s.name, s.action.name) for s in t.strips]) for t in (ad.nla_tracks if ad else [])])
        for f in [1, 100, 500, 1000, 2000, 3000]:
            bpy.context.scene.frame_set(f)
            vals = {k.name: round(k.value, 3) for k in sk.key_blocks if abs(k.value) > 1e-5}
            print('  frame', f, vals)
        if ad and ad.action:
            for fc in ad.action.fcurves[:8]:
                print('  fc', fc.data_path, len(fc.keyframe_points), 'eval500', fc.evaluate(500))
