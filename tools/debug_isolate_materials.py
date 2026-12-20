import bpy, bmesh, sys, os
path, outdir = sys.argv[sys.argv.index('--') + 1:][:2]
frame = int(sys.argv[sys.argv.index('--') + 3]) if len(sys.argv) > sys.argv.index('--') + 3 else 1000
bpy.ops.wm.open_mainfile(filepath=path)
os.makedirs(outdir, exist_ok=True)
scene = bpy.context.scene
scene.frame_set(frame)
ob = next(o for o in scene.objects if o.type == 'MESH')
deps = bpy.context.evaluated_depsgraph_get()
eval_ob = ob.evaluated_get(deps)
eval_me = eval_ob.to_mesh().copy()
eval_ob.to_mesh_clear()
names = [m.name for m in eval_me.materials]
print('mats', list(enumerate(names)))
# group by material name predicates
cats = {
    'body': lambda n: n == 'cf_m_body',
    'face_skin': lambda n: n.startswith('cf_m_face'),
    'jacket': lambda n: 'jacket' in n or 'deco01' in n or 'emblem' in n,
    'jacket_blue': lambda n: 'top_jacket' in n,
    'deco': lambda n: 'deco01' in n,
    'emblem': lambda n: 'emblem' in n,
    'skirt': lambda n: 'skirt' in n,
    'inner': lambda n: 'inner01' in n,
    'bra': lambda n: 'bra_01' in n,
    'shorts': lambda n: 'shorts' in n,
    'hair': lambda n: 'hair' in n,
    'socks': lambda n: 'socks' in n,
    'shoes': lambda n: 'shoes' in n,
    'eyes': lambda n: any(x in n for x in ('eyeline','hitomi','sirome','mayuge','noseline','tooth','tang')),
}
for cname, pred in cats.items():
    bm = bmesh.new()
    bm.from_mesh(eval_me)
    keep = {i for i, n in enumerate(names) if pred(n)}
    delete = [f for f in bm.faces if f.material_index not in keep]
    bmesh.ops.delete(bm, geom=delete, context='FACES')
    me = bpy.data.meshes.new('iso_' + cname)
    bm.to_mesh(me); bm.free()
    # bm.to_mesh carries material indices but not the material slots
    for m in eval_me.materials:
        me.materials.append(m)
    newob = bpy.data.objects.new('iso_' + cname, me)
    scene.collection.objects.link(newob)
    # UVs survive via bmesh.  Assign generated coords if needed.
    ob.hide_render = True
    scene.render.filepath = os.path.join(outdir, cname + '.png')
    bpy.ops.render.render(write_still=True)
    print('rendered', cname, 'faces', len(me.polygons), 'mats', [names[i] for i in keep])
    ob.hide_render = True
    bpy.data.objects.remove(newob, do_unlink=True)
    # keep the copied evaluated mesh for the next category
