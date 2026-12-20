import bpy, sys, os, json, importlib
from pathlib import Path

argv = sys.argv
args = argv[argv.index('--') + 1:] if '--' in argv else []
path = args[0] if args else r'E:\kk\Koikatu\Export_PMX\20261219043046_春野千佳\model.pmx'
out = args[1] if len(args) > 1 else str(Path(__file__).with_name('probe.json'))

print('BLENDER', bpy.app.version_string)
print('has mmd_type', hasattr(bpy.types.Object, 'mmd_type'))

# locate pmx module (works under --factory-startup too)
addons_dir = Path(bpy.utils.user_resource('SCRIPTS')) / 'addons'
if str(addons_dir) not in sys.path:
    sys.path.insert(0, str(addons_dir))
from mmd_tools.core import pmx
print('pmx', pmx.__file__)
model = pmx.load(path)
print('loaded', model.name, model.name_e, 'verts', len(model.vertices), 'faces', len(model.faces),
      'bones', len(model.bones), 'morphs', len(model.morphs), 'mats', len(model.materials),
      'tex', len(model.textures))

data = {
    'name': model.name, 'name_e': model.name_e, 'comment': model.comment,
    'vertex_count': len(model.vertices), 'face_count': len(model.faces),
    'texture_count': len(model.textures), 'material_count': len(model.materials),
    'bone_count': len(model.bones), 'morph_count': len(model.morphs),
    'bones': [], 'morphs': [], 'materials': [], 'textures': [], 'display': [],
}
for i, b in enumerate(model.bones):
    loc = getattr(b.location, 'co', b.location) if hasattr(b, 'location') else None
    data['bones'].append({
        'index': i, 'name': b.name, 'name_e': getattr(b, 'name_e', ''),
        'parent': b.parent, 'location': list(loc) if loc is not None else None,
        'flags': getattr(b, 'flags', None), 'isIK': b.isIK,
        'target': getattr(b, 'target', None), 'loop': getattr(b, 'loopCount', None),
        'rotation_constraint': getattr(b, 'rotationConstraint', None),
        'ik_links': [{'target': x.target, 'min': list(x.minimumAngle) if x.minimumAngle else None, 'max': list(x.maximumAngle) if x.maximumAngle else None} for x in getattr(b, 'ik_links', [])],
        'suffix': getattr(b, 'suffix', ''),
        'is_tip': getattr(b, 'is_tip', None),
    })
for i, m in enumerate(model.morphs):
    d = {'index': i, 'name': m.name, 'name_e': getattr(m, 'name_e', ''), 'type': type(m).__name__}
    if hasattr(m, 'offsets'):
        d['offset_count'] = len(m.offsets)
        d['sample'] = []
        for x in list(m.offsets)[:3]:
            dd = {}
            for k in ('index', 'offset', 'translation', 'rotation', 'weight'):
                if hasattr(x, k):
                    v = getattr(x, k)
                    try: v = list(v)
                    except TypeError: pass
                    dd[k] = v
            d['sample'].append(dd)
    data['morphs'].append(d)
for i, m in enumerate(model.materials):
    data['materials'].append({'index': i, 'name': m.name, 'name_e': getattr(m, 'name_e', ''),
        'vertex_count': m.vertex_count, 'texture': m.texture,
        'diffuse': list(m.diffuse), 'ambient': list(m.ambient), 'specular': list(m.specular),
        'shininess': getattr(m, 'shininess', None), 'is_double_sided': getattr(m, 'is_double_sided', None),
        'edge_color': list(getattr(m, 'edge_color', [])), 'edge_size': getattr(m, 'edge_size', None),
        'sphere_texture': getattr(m, 'sphere_texture', None), 'sphere_texture_mode': getattr(m, 'sphere_texture_mode', None),
        'is_shared_toon_texture': getattr(m, 'is_shared_toon_texture', None), 'toon_texture': getattr(m, 'toon_texture', None),
        'comment': getattr(m, 'comment', '')})
for i, t in enumerate(model.textures):
    data['textures'].append({'index': i, 'path': t.path})
for i, d in enumerate(model.display):
    frames = []
    for f in d.data:
        frames.append({'type': getattr(f, 'type', None), 'index': getattr(f, 'index', None)})
    data['display'].append({'name': d.name, 'name_e': getattr(d, 'name_e', ''), 'special': getattr(d, 'special', None), 'frames': frames[:20]})

Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
print('WROTE', out)
