bl_info = {
    "name": "KKtoMMD Bridge",
    "author": "Haki-art",
    "version": (1, 10, 0),
    "blender": (3, 6, 0),
    "location": "3D View > Sidebar > KKtoMMD Bridge",
    "description": "将 Koikatsu KKBP 导出的角色一键转换为 MMD 标准 PMX，并导入 Blender 预览",
    "category": "Import-Export",
}

from . import ui


def register():
    ui.register()


def unregister():
    ui.unregister()

