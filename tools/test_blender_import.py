"""Import the generated PMX into Blender, optionally apply a VMD, and render."""
import bpy, sys, os, json, math, time
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
pmx_path = argv[0]
out_dir = argv[1]
vmd_path = argv[2] if len(argv) > 2 and argv[2] not in ('-', '') else None
frames = [int(x) for x in argv[3].split(',')] if len(argv) > 3 and argv[3] else []

os.makedirs(out_dir, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module='mmd_tools')
print('mmd_type available', hasattr(bpy.types.Object, 'mmd_type'))

res = bpy.ops.mmd_tools.import_model(
    filepath=pmx_path, scale=0.08,
    types={'MESH', 'ARMATURE', 'MORPHS', 'DISPLAY'},
    clean_model=False, remove_doubles=False, rename_bones=False,
    fix_IK_links=True, ik_loop_factor=1, log_level='ERROR')
print('IMPORT RESULT', res)
arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
print('ARM', arm, 'MESHES', len(meshes))
if arm is None:
    raise RuntimeError('no armature imported')
print('BONES', len(arm.data.bones))
for n in ['全ての親', 'センター', '上半身', '上半身2', '左腕', '左ひじ', '左手首', '左足', '左ひざ', '左足首', '左足ＩＫ', '左つま先ＩＫ', '左腕捩', '左肩P', '両目']:
    b = arm.data.bones.get(n)
    print('BONE', n, bool(b), 'head', tuple(round(x, 3) for x in b.head_local) if b else None)

info = {
    'pmx': pmx_path, 'vmd': vmd_path,
    'armature': arm.name, 'bones': len(arm.data.bones),
    'meshes': [{'name': o.name, 'verts': len(o.data.vertices), 'polys': len(o.data.polygons),
                'shape_keys': len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0,
                'materials': len(o.data.materials)} for o in meshes],
    'actions': [],
}

if vmd_path:
    root = next((o for o in bpy.context.scene.objects
                 if o.type == 'EMPTY' and getattr(o, 'mmd_type', '') == 'ROOT'), None)
    bpy.ops.object.select_all(action='DESELECT')
    target = root or arm
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    print('VMD ROOT', root.name if root else None, getattr(root, 'mmd_type', None) if root else None)
    t0 = time.time()
    r = bpy.ops.mmd_tools.import_vmd(filepath=vmd_path,
                                    files=[{'name': os.path.basename(vmd_path)}],
                                    directory=os.path.dirname(vmd_path),
                                    scale=0.08, margin=0,
                                    bone_mapper='PMX', rename_bones=False,
                                    update_scene_settings=True)
    print('VMD RESULT', r, 'sec', round(time.time() - t0, 2))
    print('FRAME RANGE', bpy.context.scene.frame_start, bpy.context.scene.frame_end, 'fps', bpy.context.scene.render.fps)
    if arm.animation_data:
        print('ACTION', arm.animation_data.action.name if arm.animation_data.action else None)
        print('NLA', len(arm.animation_data.nla_tracks))
    # record a few posed bone positions and shape key values
    for f in frames:
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        rec = {'frame': f, 'bones': {}, 'morphs': {}}
        for n in ['センター', '下半身', '上半身', '上半身2', '左腕', '左ひじ', '左手首', '左足', '左ひざ', '左足首', '左足ＩＫ']:
            pb = arm.pose.bones.get(n)
            if pb:
                rec['bones'][n] = [round(v, 5) for v in pb.matrix.translation]
        for ob in meshes:
            if ob.data.shape_keys:
                for kb in ob.data.shape_keys.key_blocks:
                    if kb.name in ('まばたき', 'あ', 'い', 'う', 'え', 'お'):
                        rec['morphs'][kb.name] = round(kb.value, 4)
        info.setdefault('posed', []).append(rec)
        print('POSE', f, rec.get('bones', {}).get('左腕'), rec.get('morphs'))

# Report animation data
if arm.animation_data and arm.animation_data.action:
    act = arm.animation_data.action
    info['actions'].append({'name': act.name, 'fcurves': len(act.fcurves), 'range': list(act.frame_range)})
    print('FCURVES', len(act.fcurves), 'range', tuple(act.frame_range))

# Render a few neutral/posed frames with Eevee.
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE'
scene.render.resolution_x = 720
scene.render.resolution_y = 1080
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.film_transparent = False
if scene.world is None:
    scene.world = bpy.data.worlds.new('World')
scene.world.color = (0.08, 0.08, 0.1)

# Bounds of all visible mesh geometry in the rest pose.
bpy.context.scene.frame_set(1)
mins = Vector((1e9, 1e9, 1e9)); maxs = Vector((-1e9, -1e9, -1e9))
deps = bpy.context.evaluated_depsgraph_get()
for ob in meshes:
    ob_eval = ob.evaluated_get(deps)
    for c in ob_eval.bound_box:
        p = ob_eval.matrix_world @ Vector(c)
        for i in range(3):
            mins[i] = min(mins[i], p[i]); maxs[i] = max(maxs[i], p[i])
center = (mins + maxs) / 2
size = maxs - mins
print('BOUNDS', tuple(round(x, 3) for x in mins), tuple(round(x, 3) for x in maxs))
info['bounds'] = {'min': list(mins), 'max': list(maxs)}

cam_data = bpy.data.cameras.new('TestCam')
cam = bpy.data.objects.new('TestCam', cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.lens = 55
# The imported MMD model faces -Y in Blender.  Front 3/4 view.
cam.location = Vector((center.x + size.z * 0.50, center.y - size.z * 2.0, center.z + size.z * 0.05))
target = Vector((center.x, center.y, center.z + size.z * 0.01))
direction = target - cam.location
cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()

# Soft studio lighting.
for name, loc, energy, color in [
    ('Key', (center.x + 2.0, center.y - 3.0, center.z + 2.5), 500, (1.0, 0.95, 0.9)),
    ('Fill', (center.x - 3.0, center.y - 2.0, center.z + 1.0), 300, (0.75, 0.85, 1.0)),
    ('Rim', (center.x, center.y + 3.0, center.z + 2.0), 400, (1.0, 1.0, 1.0)),
]:
    ld = bpy.data.lights.new(name, 'AREA'); ld.energy = energy; ld.color = color; ld.size = 3.0
    lo = bpy.data.objects.new(name, ld); scene.collection.objects.link(lo)
    lo.location = loc
    lo.rotation_euler = (target - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

# soft ambient via world nodes
scene.world.use_nodes = True
bg = scene.world.node_tree.nodes.get('Background')
if bg:
    bg.inputs[0].default_value = (0.15, 0.15, 0.18, 1.0)
    bg.inputs[1].default_value = 0.6

if frames:
    for f in frames:
        scene.frame_set(f)
        scene.render.filepath = os.path.join(out_dir, f'pose_{f:04d}.png')
        bpy.ops.render.render(write_still=True)
        print('RENDERED', scene.render.filepath)
else:
    scene.frame_set(1)
    scene.render.filepath = os.path.join(out_dir, 'neutral.png')
    bpy.ops.render.render(write_still=True)

with open(os.path.join(out_dir, 'blender_report.json'), 'w', encoding='utf-8') as f:
    json.dump(info, f, ensure_ascii=False, indent=2)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, 'test_scene.blend'))
print('DONE')
