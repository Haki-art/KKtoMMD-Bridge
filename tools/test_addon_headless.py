import bpy, sys, os, json
from pathlib import Path

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
source = argv[0]
output_root = argv[1]
out_blend = argv[2]

bpy.ops.wm.read_factory_settings(use_empty=True)
r = bpy.ops.preferences.addon_enable(module='kktommdbridge')
print('ADDON_ENABLE', r, 'in prefs', 'kktommdbridge' in bpy.context.preferences.addons)
print('HAS_SETTINGS', hasattr(bpy.context.scene, 'kktommdbridge_settings'))
print('HAS_MMD', hasattr(bpy.types.Object, 'mmd_type'))
p = bpy.context.scene.kktommdbridge_settings
p.source = source
p.output = output_root
p.outfit = -1
p.a_pose = 37.5
p.scale = 12.5
p.import_scene = True
r = bpy.ops.kktommdbridge.convert_character()
print('CONVERT_RESULT', r)
print('RESULT_PATH', p.result)
print('SUMMARY', p.summary)
print('NOTICE', p.notice)
print('ARMATURE', p.armature.name if p.armature else None)
objs = [(o.name, o.type, len(o.data.bones) if o.type == 'ARMATURE' else None) for o in bpy.context.scene.objects]
print('OBJECTS', objs)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
for o in meshes:
    print('MESH', o.name, len(o.data.vertices), len(o.data.polygons),
          len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0,
          [m.name for m in o.data.materials][:5])
print('BONES', [b.name for b in p.armature.data.bones[:30]] if p.armature else [])
# Save test blend with the add-on generated scene.
bpy.ops.wm.save_as_mainfile(filepath=out_blend)
print('SAVED', out_blend)
