import struct, sys
from pathlib import Path
from collections import Counter

p = Path(sys.argv[1])
data = p.read_bytes()
header = data[:30]
print('header', header)
print('model', data[30:50].split(b'\0')[0].decode('shift_jis', 'replace'))
o = 50
n, = struct.unpack_from('<I', data, o); o += 4
print('bone_frames', n)
bones = Counter()
frames_max = 0
rot_frames = {}
for i in range(n):
    rec = data[o:o+111]; o += 111
    name = rec[:15].split(b'\0')[0].decode('shift_jis', 'replace')
    frame, = struct.unpack_from('<I', rec, 15)
    bones[name] += 1
    frames_max = max(frames_max, frame)
    if name not in rot_frames:
        rot_frames[name] = frame
print('bone names', len(bones), 'max frame', frames_max)
print('first 80 names:')
for name, count in bones.most_common():
    print(f'{name}\t{count}')
m, = struct.unpack_from('<I', data, o); o += 4
print('morph_frames', m, 'offset', o)
morphs = Counter()
for i in range(m):
    rec = data[o:o+23]; o += 23
    name = rec[:15].split(b'\0')[0].decode('shift_jis', 'replace')
    frame, = struct.unpack_from('<I', rec, 15)
    morphs[name] += 1
print('morph names', morphs.most_common(60))
print('remaining bytes', len(data)-o)
