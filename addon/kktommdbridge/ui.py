from __future__ import annotations

import os
import re
import traceback
from datetime import datetime
from pathlib import Path

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from .kktommdbridge import __version__ as CORE_VERSION
from .kktommdbridge.convert import Converter


def _abs(path_value: str) -> Path:
    return Path(bpy.path.abspath(path_value)).expanduser().resolve()


def _has_mmd_tools() -> bool:
    return hasattr(bpy.types.Object, 'mmd_type') and hasattr(bpy.ops, 'mmd_tools')


def _ensure_mmd_tools() -> bool:
    if _has_mmd_tools():
        return True
    try:
        bpy.ops.preferences.addon_enable(module='mmd_tools')
    except Exception:
        pass
    return _has_mmd_tools()


class KKTOMMD_Settings(bpy.types.PropertyGroup):
    source: StringProperty(
        name='KKBP 导出目录',
        subtype='DIR_PATH',
        description='包含 model.pmx、Outfit NN 和 KK_*.json 的 KKBP 角色根目录')
    output: StringProperty(
        name='输出根目录',
        subtype='DIR_PATH',
        description='留空时自动使用导出目录旁的 KKtoMMD_Bridge_Output')
    outfit: IntProperty(
        name='服装编号',
        default=-1,
        min=-1,
        max=999,
        description='-1 自动选择第一套服装；0 表示 Outfit 00')
    a_pose: FloatProperty(
        name='A-pose 手臂角度',
        default=37.5,
        min=0.0,
        max=70.0,
        description='从 T-pose 向下旋转手臂的角度（度）。MMD 标准约为 37.5°')
    scale: FloatProperty(
        name='PMX 比例',
        default=12.5,
        min=1.0,
        max=100.0,
        description='PMX 单位比例；12.5 时约 1.6m 高的角色为 20 个 MMD 单位')
    eye_default: BoolProperty(
        name='匹配游戏默认眼形',
        default=True,
        description='把游戏“デフォルト”表情里的眼部开合比例烘焙到初始形态；同时补偿全部眼部形态键，避免其他表情闭眼过头')
    apply_masks: BoolProperty(
        name='应用透明遮罩',
        default=True,
        description='开启时按游戏 AM 遮罩裁掉被服装遮住的身体/衣物区域（防穿模）；关闭时使用 pre_light 完整贴图，不裁切透明遮罩')
    import_scene: BoolProperty(
        name='转换后在 Blender 中导入预览',
        default=True,
        description='使用 MMD Tools 导入生成的 PMX，便于检查骨骼、材质和形态键')
    result: StringProperty(name='输出文件', subtype='FILE_PATH')
    summary: StringProperty(name='转换摘要')
    notice: StringProperty(name='提示')
    armature: PointerProperty(name='最近导入的骨架', type=bpy.types.Object)


class KKTOMMD_OT_convert(bpy.types.Operator):
    bl_idname = 'kktommdbridge.convert_character'
    bl_label = '一键转换并导入 PMX'
    bl_description = '读取 KKBP 导出目录，生成 MMD 标准 PMX，并可直接导入 Blender 查看'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        p = context.scene.kktommdbridge_settings
        if not p.source.strip():
            self.report({'ERROR'}, '请先选择 KKBP 导出的角色根目录')
            return {'CANCELLED'}

        source = _abs(p.source)
        if not (source / 'model.pmx').is_file():
            self.report({'ERROR'}, '所选目录中没有 model.pmx，请选择角色根目录（不是 Outfit 子目录）')
            return {'CANCELLED'}

        output_root = _abs(p.output) if p.output.strip() else source.parent / 'KKtoMMD_Bridge_Output'
        label = re.sub(r'^\d{8,}_', '', source.name) or 'Koikatsu'
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        destination = output_root / f'{label}_{stamp}'
        if destination.exists():
            destination = output_root / f'{label}_{stamp}_%f'

        win = getattr(context, 'window', None)
        if win:
            win.cursor_set('WAIT')
        try:
            path, report = Converter(
                source, destination, outfit=p.outfit, a_pose=p.a_pose, scale=p.scale,
                eye_default=p.eye_default, apply_masks=p.apply_masks
            ).run()
            p.result = str(path)
            p.summary = (f"{report['bones']} 根骨骼 · {report['morphs_count']} 个日文形态键 · "
                         f"{report['ik_bones']} 组 IK · {report['triangles']} 三角面")
            notes = []
            if report.get('warnings'):
                notes.append(f"{len(report['warnings'])} 项提示")
            if report.get('textures_with_alpha_masks'):
                notes.append(f"已应用 {len(report['textures_with_alpha_masks'])} 个透明遮罩")
            p.notice = '，'.join(notes)

            if p.import_scene:
                self._import_preview(context, path, label, p)
            else:
                p.armature = None
                self.report({'INFO'}, f'PMX 已生成：{path}')
            return {'FINISHED'}
        except Exception as exc:
            traceback.print_exc()
            p.notice = str(exc)
            self.report({'ERROR'}, str(exc)[:400])
            return {'CANCELLED'}
        finally:
            if win:
                win.cursor_set('DEFAULT')

    def _import_preview(self, context, path: Path, label: str, p: KKTOMMD_Settings):
        if not _ensure_mmd_tools():
            p.armature = None
            p.notice = (p.notice + '；' if p.notice else '') + \
                'PMX 已生成，但未检测到已启用的 MMD Tools，已跳过 Blender 预览导入'
            self.report({'WARNING'}, 'PMX 已生成，请启用 MMD Tools 后手动导入')
            return

        before = set(context.scene.objects)
        bpy.ops.object.select_all(action='DESELECT')
        try:
            result = bpy.ops.mmd_tools.import_model(
                filepath=str(path),
                scale=1.0 / max(p.scale, 0.001),
                types={'MESH', 'ARMATURE', 'MORPHS', 'DISPLAY'},
                clean_model=False,
                remove_doubles=False,
                rename_bones=False,
                fix_IK_links=True,
                ik_loop_factor=1,
                log_level='ERROR',
            )
        except Exception as exc:
            traceback.print_exc()
            p.armature = None
            p.notice = (p.notice + '；' if p.notice else '') + f'PMX 已生成，但 Blender 预览导入失败：{exc}'
            self.report({'WARNING'}, 'PMX 已生成，但预览导入失败；详情见系统控制台')
            return

        created = [o for o in context.scene.objects if o not in before]
        arm = next((o for o in created if o.type == 'ARMATURE'), None)
        if 'FINISHED' not in result or arm is None:
            p.armature = None
            p.notice = (p.notice + '；' if p.notice else '') + 'PMX 已生成，但 MMD Tools 没有返回骨架'
            self.report({'WARNING'}, 'PMX 已生成，但预览导入未产生骨架')
            return

        # Give the imported hierarchy readable names.  MMD Tools normally calls
        # them Model / Model_arm / Model_mesh.
        for ob in created:
            mmd_type = getattr(ob, 'mmd_type', '')
            if mmd_type == 'ROOT':
                ob.name = label
            elif ob.type == 'ARMATURE':
                ob.name = label + '_arm'
            elif ob.type == 'MESH':
                ob.name = label + '_mesh'
        for ob in created:
            if ob.type in ('ARMATURE', 'MESH') or getattr(ob, 'mmd_type', '') == 'ROOT':
                ob.hide_set(False)

        bpy.ops.object.select_all(action='DESELECT')
        arm.select_set(True)
        context.view_layer.objects.active = arm
        p.armature = arm
        self.report({'INFO'}, f'已生成 PMX 并导入 Blender：{path}')


class KKTOMMD_OT_open_folder(bpy.types.Operator):
    bl_idname = 'kktommdbridge.open_output_folder'
    bl_label = '打开输出目录'
    bl_description = '在文件管理器中打开最近一次生成 PMX 的文件夹'

    def execute(self, context):
        p = context.scene.kktommdbridge_settings
        if not p.result:
            self.report({'WARNING'}, '还没有生成 PMX')
            return {'CANCELLED'}
        folder = Path(bpy.path.abspath(p.result)).parent
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception:
            bpy.ops.wm.path_open(filepath=str(folder))
        return {'FINISHED'}


class KKTOMMD_PT_panel(bpy.types.Panel):
    bl_idname = 'KKTOMMD_PT_main'
    bl_label = '恋活 → MMD PMX'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'KKtoMMD Bridge'
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        p = context.scene.kktommdbridge_settings

        box = layout.box()
        box.label(text='01  KKBP 导出角色目录', icon='FILE_FOLDER')
        box.prop(p, 'source', text='')
        box.label(text='选包含 model.pmx 与 Outfit NN 的根目录', icon='INFO')
        box.prop(p, 'outfit')
        box.label(text='-1 = 自动选择第一套服装', icon='NONE')

        box = layout.box()
        box.label(text='02  PMX 转换设置', icon='TOOL_SETTINGS')
        box.prop(p, 'a_pose', slider=True)
        box.prop(p, 'scale')
        box.prop(p, 'eye_default')
        box.prop(p, 'apply_masks')
        box.prop(p, 'import_scene')
        box.prop(p, 'output', text='输出到')
        if not p.output.strip():
            box.label(text='留空 = 导出目录旁的 KKtoMMD_Bridge_Output', icon='INFO')

        col = layout.column()
        col.scale_y = 1.55
        col.operator('kktommdbridge.convert_character', text='一键转换为 PMX 并导入', icon='EXPORT')

        if not _has_mmd_tools():
            warn = layout.box()
            warn.label(text='MMD Tools 尚未启用', icon='INFO')
            warn.label(text='转换时会尝试自动启用；失败仍会生成 PMX', icon='NONE')

        if p.summary:
            box = layout.box()
            box.label(text='转换完成', icon='CHECKMARK')
            box.label(text=p.summary)
            if p.notice:
                box.label(text=p.notice, icon='INFO')
            row = box.row(align=True)
            row.operator('kktommdbridge.open_output_folder', text='打开输出目录', icon='FILE_FOLDER')
            if p.armature:
                box.label(text=f'已导入骨架：{p.armature.name}', icon='ARMATURE_DATA')

        box = layout.box()
        box.label(text='转换内容', icon='DOPESHEET')
        box.label(text='· 只保留 MMD 标准骨骼（删除全部 cf_* 杂骨）')
        box.label(text='· 骨骼指向按标准 PMX 参考模型设置')
        box.label(text='· T-pose → A-pose（默认 37.5°）')
        box.label(text='· 四肢 IK / 腕捩 / 肩P / 両目')
        box.label(text='· 日文形态键：まばたき、あいうえお 等')
        box.label(text='· 贴图复制与服装透明遮罩')
        box.label(text='转换完成后即可将 model.pmx 直接拖入 MMD', icon='INFO')
        layout.label(text=f'KKtoMMD Bridge {CORE_VERSION} · Blender 3.6+')


classes = (KKTOMMD_Settings, KKTOMMD_OT_convert, KKTOMMD_OT_open_folder, KKTOMMD_PT_panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.kktommdbridge_settings = PointerProperty(type=KKTOMMD_Settings)


def unregister():
    if hasattr(bpy.types.Scene, 'kktommdbridge_settings'):
        del bpy.types.Scene.kktommdbridge_settings
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
