import bpy, sys
path = sys.argv[sys.argv.index('--') + 1]
bpy.ops.wm.open_mainfile(filepath=path)
ob = next(o for o in bpy.context.scene.objects if o.type == 'MESH')
for mat in ob.data.materials:
    if mat.name == 'cf_m_body':
        print('MAT', mat.name, 'blend', mat.blend_method)
        for n in mat.node_tree.nodes:
            print('NODE', n.name, n.type, n.label)
            if n.type == 'TEX_IMAGE':
                print(' IMG', n.image.name if n.image else None, n.image.size[:] if n.image else None, n.image.alpha_mode if n.image else None)
            if n.type == 'BSDF_PRINCIPLED':
                print(' ALPHA', n.inputs['Alpha'].default_value, 'linked', n.inputs['Alpha'].is_linked, [(l.from_node.name, l.from_socket.name) for l in n.inputs['Alpha'].links])
        for l in mat.node_tree.links:
            print('LINK', l.from_node.name, l.from_socket.name, '->', l.to_node.name, l.to_socket.name)
        img = next((n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image), None)
        if img:
            import numpy as np
            a = np.empty(len(img.pixels), dtype=np.float32); img.pixels.foreach_get(a); a = a.reshape(-1, 4)[:, 3]
            print(' alpha stats', a.min(), a.max(), (a < .99).sum(), len(a))
