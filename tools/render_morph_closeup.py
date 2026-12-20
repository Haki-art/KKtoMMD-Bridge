"""Render a mouth close-up with a chosen shape key at a given value."""
import bpy, sys, os
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
pmx_path, out_path, morph_name, morph_value = argv[0], argv[1], argv[2], float(argv[3])

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module='mmd_tools')
bpy.ops.mmd_tools.import_model(
    filepath=pmx_path, scale=0.08,
    types={'MESH', 'ARMATURE', 'MORPHS', 'DISPLAY'},
    clean_model=False, remove_doubles=False, rename_bones=False,
    fix_IK_links=True, ik_loop_factor=1, log_level='ERROR')

mesh = next(o for o in bpy.context.scene.objects if o.type == 'MESH' and o.data.shape_keys)
print('MESH', mesh.name, 'keys', len(mesh.data.shape_keys.key_blocks))
for kb in mesh.data.shape_keys.key_blocks:
    if kb.name == morph_name:
        kb.value = morph_value
        print('SET_KEY', kb.name, kb.value)

# Find the tooth material and the world-space bounds of its vertices.
mat_ids = [i for i, m in enumerate(mesh.data.materials) if m and m.name.startswith('cf_m_tooth')]
tooth_verts = set()
for poly in mesh.data.polygons:
    if poly.material_index in mat_ids:
        tooth_verts.update(poly.vertices)
print('TOOTH_MATS', [mesh.data.materials[i].name for i in mat_ids], 'VERTS', len(tooth_verts))
world = [mesh.matrix_world @ mesh.data.vertices[i].co for i in tooth_verts]
mn = Vector((min(p.x for p in world), min(p.y for p in world), min(p.z for p in world)))
mx = Vector((max(p.x for p in world), max(p.y for p in world), max(p.z for p in world)))
center = (mn + mx) / 2
print('TOOTH_BOUNDS', tuple(round(v, 4) for v in mn), tuple(round(v, 4) for v in mx))

scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE'
scene.render.resolution_x = 800
scene.render.resolution_y = 800
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
if scene.world is None:
    scene.world = bpy.data.worlds.new('World')
scene.world.use_nodes = True
bg = scene.world.node_tree.nodes.get('Background')
bg.inputs[0].default_value = (0.16, 0.16, 0.19, 1.0)
bg.inputs[1].default_value = 0.7

cam_data = bpy.data.cameras.new('MouthCam')
cam_data.lens = 85
cam = bpy.data.objects.new('MouthCam', cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam.location = Vector((center.x, center.y - 0.52, center.z + 0.035))
target = Vector((center.x, center.y, center.z + 0.045))
cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()

for name, loc, energy, size in [
    ('Key', (center.x + 0.35, center.y - 0.7, center.z + 0.35), 80, 0.6),
    ('Fill', (center.x - 0.45, center.y - 0.5, center.z + 0.15), 35, 0.6),
]:
    ld = bpy.data.lights.new(name, 'AREA')
    ld.energy = energy
    ld.size = size
    lo = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(lo)
    lo.location = loc
    lo.rotation_euler = (target - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

scene.render.filepath = out_path
bpy.ops.render.render(write_still=True)
print('RENDERED', out_path)
