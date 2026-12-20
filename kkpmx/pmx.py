"""Small, dependency-free PMX 2.0 reader/writer.

The converter needs to preserve the original PMX topology exactly while changing
bones, weights, morphs and materials.  MMD Tools is used later (optionally) only
to display the finished model in Blender; the conversion core does not depend on
it.  Only the PMX feature set needed by KKBP exports and by our generated model
is implemented, and unknown optional data is rejected instead of written wrong.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Iterable

PMX_MAGIC = b"PMX "
PMX_VERSION = 2.0


class PmxError(Exception):
    pass


def _vec(values, n):
    values = tuple(float(v) for v in values)
    if len(values) != n:
        raise PmxError(f"vector length {len(values)} != {n}")
    return values


@dataclass
class IKLink:
    target: int = -1
    minimum_angle: tuple | None = None
    maximum_angle: tuple | None = None


@dataclass
class Bone:
    name: str = ""
    name_en: str = ""
    position: tuple = (0.0, 0.0, 0.0)
    parent: int = -1
    layer: int = 0
    is_rotatable: bool = True
    is_movable: bool = True
    visible: bool = True
    controllable: bool = True
    is_ik: bool = False
    # either a bone index (int) or a (x,y,z) offset
    display_connection: tuple = (0.0, 0.0, 0.0)
    has_additional_rotate: bool = False
    has_additional_location: bool = False
    additional_transform: tuple | None = None  # (bone index, factor)
    axis: tuple | None = None
    local_axis_x: tuple | None = None
    local_axis_z: tuple | None = None
    after_physics: bool = False
    external_key: int | None = None
    ik_target: int = -1
    ik_loop: int = 40
    ik_angle: float = 2.0
    ik_links: list[IKLink] = field(default_factory=list)


@dataclass
class Vertex:
    co: tuple = (0.0, 0.0, 0.0)
    normal: tuple = (0.0, 1.0, 0.0)
    uv: tuple = (0.0, 0.0)
    additional_uvs: list[tuple] = field(default_factory=list)
    weight_type: int = 0  # 0 BDEF1, 1 BDEF2, 2 BDEF4, 3 SDEF
    bones: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    weights: list[float] = field(default_factory=lambda: [1.0, 0.0, 0.0, 0.0])
    sdef: tuple | None = None
    edge_scale: float = 1.0

    def normalized(self) -> list[tuple[int, float]]:
        pairs = [(b, w) for b, w in zip(self.bones, self.weights) if w > 1e-8]
        total = sum(w for _, w in pairs)
        if not pairs or total <= 1e-8:
            return [(0, 1.0)]
        return [(b, w / total) for b, w in pairs]


@dataclass
class Material:
    name: str = ""
    name_en: str = ""
    diffuse: tuple = (1.0, 1.0, 1.0, 1.0)
    specular: tuple = (0.0, 0.0, 0.0)
    shininess: float = 5.0
    ambient: tuple = (0.5, 0.5, 0.5)
    double_sided: bool = True
    drop_shadow: bool = True
    self_shadow_map: bool = True
    self_shadow: bool = True
    edge: bool = True
    edge_color: tuple = (0.15, 0.1, 0.1, 1.0)
    edge_size: float = 0.35
    texture: int = -1
    sphere_texture: int = -1
    sphere_mode: int = 0
    shared_toon: bool = True
    toon_texture: int = 0
    comment: str = ""
    face_count: int = 0  # number of indices, not number of triangles


@dataclass
class DisplayItem:
    name: str = ""
    name_en: str = ""
    special: bool = False
    items: list[tuple[int, int]] = field(default_factory=list)  # (kind, index)


@dataclass
class VertexMorphOffset:
    index: int = 0
    offset: tuple = (0.0, 0.0, 0.0)


@dataclass
class GroupMorphOffset:
    index: int = 0
    factor: float = 1.0


@dataclass
class Morph:
    name: str = ""
    name_en: str = ""
    category: int = 0  # 0 system, 1 brow, 2 eye, 3 mouth, 4 other
    type: int = 1  # 0 group, 1 vertex
    offsets: list = field(default_factory=list)


@dataclass
class Model:
    name: str = ""
    name_en: str = ""
    comment: str = ""
    comment_en: str = ""
    vertices: list[Vertex] = field(default_factory=list)
    faces: list[tuple[int, int, int]] = field(default_factory=list)
    textures: list[str] = field(default_factory=list)
    materials: list[Material] = field(default_factory=list)
    bones: list[Bone] = field(default_factory=list)
    morphs: list[Morph] = field(default_factory=list)
    display: list[DisplayItem] = field(default_factory=list)

    def bone_names(self) -> list[str]:
        return [b.name for b in self.bones]


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.o = 0
        self.enc = "utf-16-le"
        self.add_uv = 0
        self.vsize = 4
        self.tsize = 4
        self.msize = 4
        self.bsize = 4
        self.mosize = 4
        self.rsize = 4

    def unpack(self, fmt):
        size = struct.calcsize("<" + fmt)
        if self.o + size > len(self.data):
            raise PmxError("unexpected end of PMX file")
        values = struct.unpack_from("<" + fmt, self.data, self.o)
        self.o += size
        return values

    def u8(self):
        return self.unpack("B")[0]

    def i8(self):
        return self.unpack("b")[0]

    def i32(self):
        return self.unpack("i")[0]

    def f32(self):
        return self.unpack("f")[0]

    def vec(self, n):
        return self.unpack("f" * n)

    def string(self):
        n = self.i32()
        if n < 0 or self.o + n > len(self.data):
            raise PmxError("invalid PMX string length")
        raw = self.data[self.o:self.o + n]
        self.o += n
        try:
            return raw.decode(self.enc)
        except UnicodeDecodeError:
            return raw.decode("utf-8", "replace")

    def index(self, size, signed=True):
        if size not in (1, 2, 4):
            raise PmxError(f"unsupported index size {size}")
        fmt = {1: "b" if signed else "B", 2: "h" if signed else "H", 4: "i" if signed else "I"}[size]
        return self.unpack(fmt)[0]


def loads(data: bytes, stop_after_bones: bool = False) -> Model:
    r = _Reader(data)
    if data[:4] != PMX_MAGIC:
        raise PmxError("not a PMX file")
    r.o = 4
    version = r.f32()
    if abs(version - 2.0) > 1e-4:
        raise PmxError(f"unsupported PMX version {version}")
    globals_count = r.u8()
    if globals_count < 8:
        raise PmxError("truncated PMX header")
    globals_bytes = [r.u8() for _ in range(globals_count)]
    encoding_index, r.add_uv = globals_bytes[0], globals_bytes[1]
    r.enc = "utf-16-le" if encoding_index == 0 else "utf-8"
    r.vsize, r.tsize, r.msize, r.bsize, r.mosize, r.rsize = globals_bytes[2:8]
    if r.add_uv not in (0, 1, 2, 3, 4):
        raise PmxError(f"invalid additional UV count {r.add_uv}")

    m = Model()
    m.name, m.name_en, m.comment, m.comment_en = r.string(), r.string(), r.string(), r.string()

    n = r.i32()
    if n < 0:
        raise PmxError("negative vertex count")
    for _ in range(n):
        v = Vertex()
        v.co = r.vec(3)
        v.normal = r.vec(3)
        v.uv = r.vec(2)
        v.additional_uvs = [r.vec(4) for _ in range(r.add_uv)]
        v.weight_type = r.u8()
        if v.weight_type == 0:
            v.bones = [r.index(r.bsize), 0, 0, 0]
            v.weights = [1.0, 0.0, 0.0, 0.0]
        elif v.weight_type == 1:
            b0, b1 = r.index(r.bsize), r.index(r.bsize)
            w0 = r.f32()
            v.bones = [b0, b1, 0, 0]
            v.weights = [w0, 1.0 - w0, 0.0, 0.0]
        elif v.weight_type in (2, 4):
            if v.weight_type == 4:
                # PMX 2.1 QDEF: same 4 bone / 4 weight payload as BDEF4.
                v.weight_type = 2
            v.bones = [r.index(r.bsize) for _ in range(4)]
            v.weights = list(r.vec(4))
        elif v.weight_type == 3:
            b0, b1 = r.index(r.bsize), r.index(r.bsize)
            w0 = r.f32()
            c = r.vec(3)
            r0 = r.vec(3)
            r1 = r.vec(3)
            v.bones = [b0, b1, 0, 0]
            v.weights = [w0, 1.0 - w0, 0.0, 0.0]
            v.sdef = (c, r0, r1)
        else:
            raise PmxError(f"unsupported vertex weight type {v.weight_type}")
        v.edge_scale = r.f32()
        m.vertices.append(v)

    idx_count = r.i32()
    if idx_count % 3:
        raise PmxError("face index count is not a multiple of 3")
    m.faces = [tuple(r.index(r.vsize, signed=False) for _ in range(3)) for _ in range(idx_count // 3)]

    for _ in range(r.i32()):
        m.textures.append(r.string())

    for _ in range(r.i32()):
        mat = Material()
        mat.name, mat.name_en = r.string(), r.string()
        mat.diffuse = r.vec(4)
        mat.specular = r.vec(3)
        mat.shininess = r.f32()
        mat.ambient = r.vec(3)
        flags = r.u8()
        mat.double_sided = bool(flags & 1)
        mat.drop_shadow = bool(flags & 2)
        mat.self_shadow_map = bool(flags & 4)
        mat.self_shadow = bool(flags & 8)
        mat.edge = bool(flags & 16)
        mat.edge_color = r.vec(4)
        mat.edge_size = r.f32()
        mat.texture = r.index(r.tsize)
        mat.sphere_texture = r.index(r.tsize)
        mat.sphere_mode = r.i8()
        mat.shared_toon = r.i8() == 1
        mat.toon_texture = r.i8() if mat.shared_toon else r.index(r.tsize)
        mat.comment = r.string()
        mat.face_count = r.i32()
        m.materials.append(mat)

    for _ in range(r.i32()):
        b = Bone()
        b.name, b.name_en = r.string(), r.string()
        b.position = r.vec(3)
        b.parent = r.index(r.bsize)
        b.layer = r.i32()
        flags = r.unpack("H")[0]
        b.is_rotatable = bool(flags & 0x0002)
        b.is_movable = bool(flags & 0x0004)
        b.visible = bool(flags & 0x0008)
        b.controllable = bool(flags & 0x0010)
        b.is_ik = bool(flags & 0x0020)
        b.display_connection = r.index(r.bsize) if flags & 0x0001 else r.vec(3)
        b.has_additional_rotate = bool(flags & 0x0100)
        b.has_additional_location = bool(flags & 0x0200)
        if b.has_additional_rotate or b.has_additional_location:
            b.additional_transform = (r.index(r.bsize), r.f32())
        if flags & 0x0400:
            b.axis = r.vec(3)
        if flags & 0x0800:
            b.local_axis_x, b.local_axis_z = r.vec(3), r.vec(3)
        b.after_physics = bool(flags & 0x1000)
        if flags & 0x2000:
            b.external_key = r.i32()
        if b.is_ik:
            b.ik_target = r.index(r.bsize)
            b.ik_loop = r.i32()
            b.ik_angle = r.f32()
            for _ in range(r.i32()):
                link = IKLink(r.index(r.bsize))
                if r.u8() == 1:
                    link.minimum_angle = r.vec(3)
                    link.maximum_angle = r.vec(3)
                b.ik_links.append(link)
        m.bones.append(b)

    if stop_after_bones:
        return m

    for _ in range(r.i32()):
        mo = Morph()
        mo.name, mo.name_en = r.string(), r.string()
        mo.category, mo.type = r.i8(), r.i8()
        count = r.i32()
        for _ in range(count):
            if mo.type == 1:
                mo.offsets.append(VertexMorphOffset(r.index(r.vsize, signed=False), r.vec(3)))
            elif mo.type == 0:
                mo.offsets.append(GroupMorphOffset(r.index(r.mosize), r.f32()))
            else:
                raise PmxError(f"unsupported morph type {mo.type} in input")
        m.morphs.append(mo)

    for _ in range(r.i32()):
        d = DisplayItem(r.string(), r.string(), r.u8() == 1)
        for _ in range(r.i32()):
            kind = r.u8()
            d.items.append((kind, r.index(r.bsize if kind == 0 else r.mosize)))
        m.display.append(d)

    if r.i32() != 0 or r.i32() != 0:
        raise PmxError("rigid bodies / joints are not supported by this converter")
    if r.o != len(data):
        # PMX files should end exactly here; surplus bytes are safer to surface.
        raise PmxError(f"unexpected trailing bytes: {len(data) - r.o}")
    return m


def load(path: str | Path, stop_after_bones: bool = False) -> Model:
    return loads(Path(path).read_bytes(), stop_after_bones=stop_after_bones)


class _Writer:
    def __init__(self, encoding="utf-16-le", enc_index=0):
        self.buf = bytearray()
        self.enc = encoding
        self.enc_index = enc_index

    def pack(self, fmt, *values):
        self.buf += struct.pack("<" + fmt, *values)

    def i32(self, v):
        self.pack("i", int(v))

    def f32(self, v):
        self.pack("f", float(v))

    def vec(self, values):
        self.pack("f" * len(values), *[float(v) for v in values])

    def string(self, value):
        raw = str(value).encode(self.enc)
        self.i32(len(raw))
        self.buf += raw

    def index(self, value, size, signed=True):
        fmt = {1: "b" if signed else "B", 2: "h" if signed else "H", 4: "i" if signed else "I"}[size]
        self.pack(fmt, int(value))


def dumps(model: Model) -> bytes:
    """Serialize a model with a conservative, MMD-friendly layout.

    Indices are stored with 4-byte width.  Text is UTF-16LE, which every PMX
    reader (including MMD and MMD Tools) supports.  Vertices are written as
    BDEF4; two-bone vertices are written as BDEF2 to keep their data small.
    """
    w = _Writer()
    w.buf += PMX_MAGIC
    w.f32(PMX_VERSION)
    w.pack("B", 8)
    w.pack("B", 0)  # UTF-16LE
    w.pack("B", 0)  # additional UVs
    w.pack("B", 4)  # vertex index size
    w.pack("B", 4)  # texture
    w.pack("B", 4)  # material
    w.pack("B", 4)  # bone
    w.pack("B", 4)  # morph
    w.pack("B", 4)  # rigid
    w.string(model.name)
    w.string(model.name_en)
    w.string(model.comment)
    w.string(model.comment_en)

    w.i32(len(model.vertices))
    for v in model.vertices:
        w.vec(v.co)
        w.vec(v.normal)
        w.vec(v.uv)
        # all generated vertices have no extra UVs
        if v.weight_type == 0:
            w.pack("B", 0)
            w.index(v.bones[0] if v.bones else 0, 4)
        elif v.weight_type == 1:
            w.pack("B", 1)
            w.index(v.bones[0], 4)
            w.index(v.bones[1], 4)
            w.f32(v.weights[0])
        elif v.weight_type == 3 and v.sdef is not None:
            w.pack("B", 3)
            w.index(v.bones[0], 4)
            w.index(v.bones[1], 4)
            w.f32(v.weights[0])
            w.vec(v.sdef[0])
            w.vec(v.sdef[1])
            w.vec(v.sdef[2])
        else:
            w.pack("B", 2)
            for i in range(4):
                w.index(v.bones[i], 4)
            for i in range(4):
                w.f32(v.weights[i])
        w.f32(v.edge_scale)

    w.i32(len(model.faces) * 3)
    for tri in model.faces:
        for i in tri:
            w.index(i, 4, signed=False)

    w.i32(len(model.textures))
    for t in model.textures:
        w.string(t)

    w.i32(len(model.materials))
    for mat in model.materials:
        w.string(mat.name)
        w.string(mat.name_en)
        w.vec(mat.diffuse)
        w.vec(mat.specular)
        w.f32(mat.shininess)
        w.vec(mat.ambient)
        flags = ((1 if mat.double_sided else 0) | (2 if mat.drop_shadow else 0) |
                 (4 if mat.self_shadow_map else 0) | (8 if mat.self_shadow else 0) |
                 (16 if mat.edge else 0))
        w.pack("B", flags)
        w.vec(mat.edge_color)
        w.f32(mat.edge_size)
        w.index(mat.texture, 4)
        w.index(mat.sphere_texture, 4)
        w.pack("b", int(mat.sphere_mode))
        if mat.shared_toon:
            w.pack("b", 1)
            w.pack("b", int(mat.toon_texture))
        else:
            w.pack("b", 0)
            w.index(mat.toon_texture, 4)
        w.string(mat.comment)
        w.i32(mat.face_count)

    w.i32(len(model.bones))
    for b in model.bones:
        w.string(b.name)
        w.string(b.name_en)
        w.vec(b.position)
        w.index(b.parent, 4)
        w.i32(b.layer)
        flags = 0
        if isinstance(b.display_connection, int):
            flags |= 0x0001
        if b.is_rotatable: flags |= 0x0002
        if b.is_movable: flags |= 0x0004
        if b.visible: flags |= 0x0008
        if b.controllable: flags |= 0x0010
        if b.is_ik: flags |= 0x0020
        if b.has_additional_rotate: flags |= 0x0100
        if b.has_additional_location: flags |= 0x0200
        if b.axis is not None: flags |= 0x0400
        if b.local_axis_x is not None and b.local_axis_z is not None: flags |= 0x0800
        if b.after_physics: flags |= 0x1000
        if b.external_key is not None: flags |= 0x2000
        w.pack("H", flags)
        if flags & 0x0001:
            w.index(b.display_connection, 4)
        else:
            w.vec(b.display_connection)
        if flags & 0x0300:
            if b.additional_transform is None:
                raise PmxError(f"missing additional transform for {b.name}")
            w.index(b.additional_transform[0], 4)
            w.f32(b.additional_transform[1])
        if flags & 0x0400:
            w.vec(b.axis)
        if flags & 0x0800:
            w.vec(b.local_axis_x)
            w.vec(b.local_axis_z)
        if flags & 0x2000:
            w.i32(b.external_key)
        if b.is_ik:
            w.index(b.ik_target, 4)
            w.i32(b.ik_loop)
            w.f32(b.ik_angle)
            w.i32(len(b.ik_links))
            for link in b.ik_links:
                w.index(link.target, 4)
                if link.minimum_angle is not None and link.maximum_angle is not None:
                    w.pack("B", 1)
                    w.vec(link.minimum_angle)
                    w.vec(link.maximum_angle)
                else:
                    w.pack("B", 0)

    w.i32(len(model.morphs))
    for mo in model.morphs:
        w.string(mo.name)
        w.string(mo.name_en)
        w.pack("b", int(mo.category))
        w.pack("b", int(mo.type))
        w.i32(len(mo.offsets))
        for off in mo.offsets:
            if mo.type == 1:
                w.index(off.index, 4, signed=False)
                w.vec(off.offset)
            elif mo.type == 0:
                w.index(off.index, 4)
                w.f32(off.factor)
            else:
                raise PmxError(f"cannot write morph type {mo.type}")

    w.i32(len(model.display))
    for d in model.display:
        w.string(d.name)
        w.string(d.name_en)
        w.pack("B", 1 if d.special else 0)
        w.i32(len(d.items))
        for kind, index in d.items:
            w.pack("B", int(kind))
            w.index(index, 4)
    w.i32(0)  # rigid bodies
    w.i32(0)  # joints
    return bytes(w.buf)


def save(path: str | Path, model: Model) -> None:
    Path(path).write_bytes(dumps(model))
