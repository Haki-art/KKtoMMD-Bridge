import bpy, sys, os
path, outdir = sys.argv[sys.argv.index('--') + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=path)
os.makedirs(outdir, exist_ok=True)
scene = bpy.context.scene
scene.frame_set(1000)
ob = next(o for o in scene.objects if o.type == 'MESH')
mat_names = {i: m.name for i, m in enumerate(ob.data.materials)}
print('materials', mat_names)
# collect principled nodes per material
def set_alpha(mat, value):
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            n.inputs['Alpha'].default_value = value
        if n.type == 'BSDF_TRANSPARENT':
            pass
    mat.blend_method = 'BLEND'

groups = {
    'body': [11],
    'jacket': [16, 17],
    'skirt': [18],
    'inner_bra_shorts': [14, 15, 19, 20],
    'face_eyes': [0,1,2,3,4,5,6,7,8,9,10,12],
    'hair': [13, 23],
    'socks_shoes': [21, 22],
}
for gname, idxs in groups.items():
    for i, mat in enumerate(ob.data.materials):
        set_alpha(mat, 1.0 if i in idxs else 0.0)
    scene.render.filepath = os.path.join(outdir, gname + '.png')
    bpy.ops.render.render(write_still=True)
    print('rendered', gname)
