bl_info = {
    "name": "KKPMX One-Click | 恋活一键转 PMX",
    "author": "KKPMX One-Click",
    "version": (1, 8, 0),
    "blender": (3, 6, 0),
    "location": "3D View > Sidebar > KKPMX",
    "description": "将 Koikatsu KKBP 导出的角色一键转换为 MMD 标准 PMX，并导入 Blender 预览",
    "category": "Import-Export",
}

from . import ui


def register():
    ui.register()


def unregister():
    ui.unregister()

