import bpy, sys
path = sys.argv[sys.argv.index('--') + 1]
bpy.ops.wm.open_mainfile(filepath=path)
ob = next(o for o in bpy.context.scene.objects if o.type == 'MESH')
for i, mat in enumerate(ob.data.materials):
    print('MAT', i, mat.name, 'blend', getattr(mat, 'blend_method', None), 'surface', getattr(mat, 'surface_render_method', None))
    if mat.use_nodes:
        for n in mat.node_tree.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                print('  alpha', round(n.inputs['Alpha'].default_value, 3), 'base linked', n.inputs['Base Color'].is_linked, 'alpha linked', n.inputs['Alpha'].is_linked)
            if n.type == 'TEX_IMAGE':
                print('  tex', n.image.name if n.image else None, n.image.filepath if n.image else None)
# print active material slots / polygons count per material
from collections import Counter
print('POLYMAT', Counter(p.material_index for p in ob.data.polygons))
