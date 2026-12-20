import bpy, sys
from pathlib import Path
argv = sys.argv[sys.argv.index('--') + 1:]
zip_path, source, output_root, blend = argv

bpy.ops.wm.read_factory_settings(use_empty=True)
r = bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True)
print('ADDON_INSTALL', r)
r = bpy.ops.preferences.addon_enable(module='kktommdbridge')
print('ADDON_ENABLE', r, 'in prefs', 'kktommdbridge' in bpy.context.preferences.addons)
import addon_utils
scanned = [m for m in addon_utils.modules(refresh=True) if m.__name__ == 'kktommdbridge']
print('ADDON_SCAN', [(m.__file__, m.bl_info.get('version')) for m in scanned])
p = bpy.context.scene.kktommdbridge_settings
p.source = source
p.output = output_root
p.outfit = -1
p.import_scene = True
r = bpy.ops.kktommdbridge.convert_character()
print('CONVERT_RESULT', r)
print('RESULT_PATH', p.result)
print('SUMMARY', p.summary)
print('NOTICE', p.notice)
print('ARMATURE', p.armature.name if p.armature else None)
for o in bpy.context.scene.objects:
    print('OBJ', o.name, o.type, len(o.data.bones) if o.type == 'ARMATURE' else '')
bpy.ops.wm.save_as_mainfile(filepath=blend)
print('SAVED', blend)
