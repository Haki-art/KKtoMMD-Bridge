import struct, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kktommdbridge import pmx

vmd_path = sys.argv[1]
pmx_path = sys.argv[2]
data = Path(vmd_path).read_bytes()
o = 50
n, = struct.unpack_from('<I', data, o); o += 4
counts = Counter()
first = {}
for i in range(n):
    rec = data[o:o+111]; o += 111
    name = rec[:15].split(b'\0')[0].decode('shift_jis', 'replace')
    frame, = struct.unpack_from('<I', rec, 15)
    counts[name] += 1
    first[name] = min(first.get(name, 10**9), frame)
m = pmx.load(pmx_path)
bones = set(b.name for b in m.bones)
missing = [(name, counts[name]) for name in counts if name not in bones]
missing.sort(key=lambda x: -x[1])
print('vmd bones', len(counts), 'model bones', len(bones), 'missing', len(missing))
print('missing (track count, first frame):')
for name, c in missing:
    print(repr(name), c, first[name])
print('present major:')
for name, c in counts.most_common(45):
    if name in bones:
        print('  ', repr(name), c)
