import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
data = json.loads((root / 'tests' / 'ref_display_for_our.json').read_text(encoding='utf-8'))
lines = [
    '"""Display-connection data copied from the supplied standard PMX reference.',
    '',
    'Values are (kind, ...):',
    '  ("bone", target_name)   point at another bone',
    '  ("vec", nx, ny, nz, reference_length)   unit vector + MMD-unit length',
    '  ("none",)               reference leaves displayConnection = -1',
    '  None                    bone is not present in the reference (use local fallback)',
    '"""',
    'REFERENCE_DISPLAY = {',
]
for name, value in data.items():
    if value is None:
        lines.append(f'    {name!r}: None,')
    elif value[0] == 'bone':
        lines.append(f'    {name!r}: ("bone", {value[1]!r}),')
    elif value[0] == 'vec':
        nx, ny, nz = value[1]
        lines.append(f'    {name!r}: ("vec", {nx:.6f}, {ny:.6f}, {nz:.6f}, {value[2]:.4f}),')
    elif value[0] == 'none':
        lines.append(f'    {name!r}: ("none",),')
    else:
        raise ValueError((name, value))
lines += ['}', '', '# Reference head height in MMD units (reference PMX).',
          'REFERENCE_HEAD_Y = 17.32', '']
(root / 'kktommdbridge' / 'display_ref.py').write_text('\n'.join(lines), encoding='utf-8')
print('written', root / 'kktommdbridge' / 'display_ref.py')
