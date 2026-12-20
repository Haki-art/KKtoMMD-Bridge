from pathlib import Path
from collections import defaultdict
import sys
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from kktommdbridge import pmx
from kktommdbridge.convert import MORPHS, MOUTH_GROUPS, EYE_GROUPS, BROW_GROUPS, _morph_parts

src = Path(r'E:\kk\Koikatu\Export_PMX\20261219043046_春野千佳\model.pmx')
m = pmx.load(src)
groups = defaultdict(lambda: defaultdict(list))
for mo in m.morphs:
    if mo.type != 1:
        continue
    group, suffix = _morph_parts(mo.name)
    if group and suffix:
        groups[group][suffix].append(mo)

print('--- per target morph: available source suffixes by group ---')
for mmd, panel, group_names, suffix, english in MORPHS:
    print(f'### {mmd} ({suffix})')
    for g in group_names:
        hits = []
        for s, mos in groups.get(g, {}).items():
            if s == suffix or set(s.split('_')) & set(suffix.split('_')):
                hits.append(f'{s}({len(mos[0].offsets)})')
        print(' ', g, '=>', ', '.join(sorted(hits)) if hits else '-')

print('\n--- all suffixes for kuti_ha / kuti_sita ---')
for g in ['kuti_ha', 'kuti_sita']:
    print(g, '=>', ', '.join(f'{s}({len(mos[0].offsets)})' for s, mos in sorted(groups[g].items())))
