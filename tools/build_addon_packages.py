"""Build the legacy add-on and Blender 4.2+ extension packages.

Legacy package (Blender 3.6):
    kktommdbridge/__init__.py + nested core + ui.py

Extension package (Blender 4.2+):
    blender_manifest.toml + __init__.py + nested core + ui.py at ZIP root

The extension package cannot be installed on Blender 3.6, and the legacy
package is intended for 3.6 and older legacy installers.  Both contain the same
source tree.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / 'addon' / 'kktommdbridge'
CORE = ROOT / 'kktommdbridge'
DIST = ROOT / 'dist'


def version() -> str:
    text = (CORE / '__init__.py').read_text(encoding='utf-8')
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not match:
        raise RuntimeError('cannot determine core version')
    return match.group(1)


def sync_core() -> None:
    """Keep the copy embedded in the add-on synchronized with the core."""
    target = ADDON / 'kktommdbridge'
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(CORE.glob('*.py')):
        shutil.copy2(path, target / path.name)


def addon_files() -> list[Path]:
    files = []
    for path in sorted(ADDON.rglob('*')):
        if not path.is_file():
            continue
        if '__pycache__' in path.parts or path.suffix in {'.pyc', '.pyo'}:
            continue
        files.append(path)
    return files


def write_zip(target: Path, records: list[tuple[Path, str]]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source, arcname in records:
            archive.write(source, arcname)


def check_manifest(ver: str) -> None:
    manifest = (ADDON / 'blender_manifest.toml').read_text(encoding='utf-8')
    if f'version = "{ver}"' not in manifest:
        raise RuntimeError('blender_manifest.toml version does not match core version')
    bl_info = (ADDON / '__init__.py').read_text(encoding='utf-8')
    tuple_version = ', '.join(ver.split('.'))
    if f'"version": ({tuple_version})' not in bl_info:
        raise RuntimeError('bl_info version does not match core version')


def main() -> int:
    sync_core()
    ver = version()
    check_manifest(ver)
    files = addon_files()

    legacy = DIST / f'KKtoMMD_Bridge-{ver}.zip'
    extension = DIST / f'KKtoMMD_Bridge-{ver}-blender42plus.zip'

    # Legacy install: one top-level folder named like the add-on module.
    legacy_records = [(path, f'kktommdbridge/{path.relative_to(ADDON).as_posix()}') for path in files]
    write_zip(legacy, legacy_records)

    # Extensions Platform: manifest and __init__.py must be at the archive root.
    extension_records = [(path, path.relative_to(ADDON).as_posix()) for path in files]
    write_zip(extension, extension_records)

    print(f'built {legacy} ({legacy.stat().st_size} bytes)')
    print(f'built {extension} ({extension.stat().st_size} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
