import bpy, sys
from pathlib import Path
addons = Path(bpy.utils.user_resource('SCRIPTS')) / 'addons'
if str(addons) not in sys.path:
    sys.path.insert(0, str(addons))
from mmd_tools.core import pmx
models = {
    'miku': r'C:\Users\26407\Documents\deepseek-harness\default-workspace\kktopmx\tests\refs\miku\TDA Ocean Pianist Miku\Miku.pmx',
    'sparkle': r'C:\Users\26407\Documents\deepseek-harness\default-workspace\kktopmx\tests\refs\sparkle\星穹铁道—火花2.pmx',
    'chika': r'E:\kk\Koikatu\Export_PMX\20261219043046_春野千佳\model.pmx',
}
for label, path in models.items():
    print('===', label)
    m = pmx.load(path)
    for mo in m.morphs:
        if mo.name in ('ウィンク', 'ウィンク右', 'winkl_op', 'winkr_op', 'まばたき', 'def_cl'):
            xs = [m.vertices[o.index].co[0] for o in mo.offsets if max(abs(x) for x in o.offset) > 1e-6]
            if xs:
                print(mo.name, 'n', len(xs), 'meanx', round(sum(xs)/len(xs), 4), 'minx', round(min(xs), 3), 'maxx', round(max(xs), 3))
