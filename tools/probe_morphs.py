from pathlib import Path
from collections import Counter
import sys
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from kktommdbridge import pmx

src = Path(r'E:\kk\Koikatu\Export_PMX\20261219043046_春野千佳')
for path in [src / 'model.pmx', src / 'Outfit 00' / 'model.pmx']:
    print('===', path)
    try:
        m = pmx.load(path)
    except Exception as exc:
        print('ERR', type(exc).__name__, exc)
        continue
    print('verts', len(m.vertices), 'morphs', len(m.morphs), 'materials', len(m.materials), 'bones', len(m.bones))
    for mo in m.morphs:
        print(repr(mo.name), 'type', mo.type, 'count', len(mo.offsets), 'category', mo.category)
