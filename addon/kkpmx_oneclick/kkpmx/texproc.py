"""Optional texture post-processing.

KKBP's pre-lit body texture is opaque.  The game hides skin under clothes with
the separate `cf_m_body_AM_XX.png` alpha mask.  In MMD the body skin can poke
through clothing during strong poses unless the same mask is baked into the
texture alpha.  Inside Blender we can use bpy + numpy to do this without any
external Python package.  Outside Blender the copy is left untouched.
"""
from __future__ import annotations

import shutil
from pathlib import Path


def bpy_available() -> bool:
    try:
        import bpy  # noqa: F401
        import numpy  # noqa: F401
        return True
    except Exception:
        return False


def apply_alpha_mask(source: Path, destination: Path, masks: list[Path]) -> bool:
    """Copy source to destination, multiplying its alpha by red-channel masks.

    Returns True when masks were actually applied.  A false return can mean
    either "no mask" or "not running inside Blender".
    """
    masks = [m for m in masks if m.is_file()]
    if not masks:
        shutil.copyfile(source, destination)
        return False
    try:
        import bpy
        import numpy as np
    except Exception:
        shutil.copyfile(source, destination)
        return False

    img = bpy.data.images.load(str(source), check_existing=False)
    try:
        w, h = img.size
        if w <= 0 or h <= 0:
            raise RuntimeError("empty image")
        buf = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(buf)
        arr = buf.reshape(h, w, 4)
        for mask_path in masks:
            mimg = bpy.data.images.load(str(mask_path), check_existing=False)
            try:
                mw, mh = mimg.size
                mbuf = np.empty(mw * mh * 4, dtype=np.float32)
                mimg.pixels.foreach_get(mbuf)
                marr = mbuf.reshape(mh, mw, 4)
                # Nearest-neighbour resample is enough: the mask is a clean
                # binary coverage map, antialiasing it would only add halos.
                iy = (np.arange(h) * mh // h).clip(0, mh - 1)
                ix = (np.arange(w) * mw // w).clip(0, mw - 1)
                cover = marr[iy][:, ix, 0]
                arr[:, :, 3] *= cover
            finally:
                bpy.data.images.remove(mimg)
        img.pixels.foreach_set(arr.reshape(-1))
        img.filepath_raw = str(destination)
        img.file_format = 'PNG'
        img.save()
        return True
    finally:
        bpy.data.images.remove(img)
