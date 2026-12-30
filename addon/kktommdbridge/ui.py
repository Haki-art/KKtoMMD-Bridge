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
    try:
        return hasattr(bpy.types.Object, 'mmd_type') and hasattr(bpy.ops, 'mmd_tools')
    except Exception:
        return False


def _legacy_mmd_tools_installed() -> bool:
    try:
        for scripts in bpy.utils.script_paths():
            if (Path(scripts) / 'addons' / 'mmd_tools').is_dir():
                return True
    except Exception:
        pass
    return False


def _mmd_tools_extension_candidates() -> list[str]:
    """Return installed Blender 4.2+ extension module ids for MMD Tools."""
    candidates: list[str] = []
    try:
        preferences = bpy.context.preferences
        extensions = getattr(preferences, 'extensions', None)
        repos = getattr(extensions, 'repos', None) or []
        for repo in repos:
            if not getattr(repo, 'enabled', True):
                continue
            module = (getattr(repo, 'module', '') or '').strip()
            directory = getattr(repo, 'directory', '') or ''
            if not module or not directory:
                continue
            if not (Path(directory) / 'mmd_tools').is_dir():
                continue
            prefix = module if module.startswith('bl_ext.') else 'bl_ext.' + module
            candidates.append(prefix + '.mmd_tools')
    except Exception:
        pass
    return candidates


def _mmd_tools_enable_candidates() -> list[str]:
    """Return installed module ids for extension and legacy installs.

    Extension candidates come first.  Blender 4.2+ can still have an old
    legacy MMD Tools 2.x copy in its user scripts folder; that version is not
    compatible with Blender 4.2 materials, while the extension version is.
    """
    candidates = _mmd_tools_extension_candidates()
    if _legacy_mmd_tools_installed():
        # Blender 3.6, 4.0/4.1, and older legacy installs.
        candidates.append('mmd_tools')

    result: list[str] = []
    for module in candidates:
        if module not in result:
            result.append(module)
    return result


def _enabled_legacy_mmd_tools() -> bool:
    try:
        return 'mmd_tools' in bpy.context.preferences.addons
    except Exception:
        return False


def _mmd_tools_import_is_modern() -> bool:
    properties = _operator_property_names(bpy.ops.mmd_tools.import_model)
    return bool(properties and 'fix_ik_links' in properties)


def _ensure_mmd_tools() -> bool:
    if _has_mmd_tools():
        # Blender 4.2+ cannot use MMD Tools 2.10's shader integration.  If an
        # old legacy copy is enabled while a 4.2+ extension is installed,
        # switch to the extension automatically.
        try:
            blender_42_plus = tuple(bpy.app.version[:2]) >= (4, 2)
        except Exception:
            blender_42_plus = False
        if blender_42_plus and _enabled_legacy_mmd_tools() and not _mmd_tools_import_is_modern():
            extensions = _mmd_tools_extension_candidates()
            if extensions:
                try:
                    bpy.ops.preferences.addon_disable(module='mmd_tools')
                except Exception:
                    pass
                for module in extensions:
                    try:
                        bpy.ops.preferences.addon_enable(module=module)
                    except Exception:
                        continue
                    if _has_mmd_tools():
                        return True
                # Restore the legacy copy if the extension could not load.
                try:
                    bpy.ops.preferences.addon_enable(module='mmd_tools')
                except Exception:
                    pass
        return _has_mmd_tools()

    for module in _mmd_tools_enable_candidates():
        try:
            bpy.ops.preferences.addon_enable(module=module)
        except Exception:
            continue
        if _has_mmd_tools():
            return True
    return _has_mmd_tools()


def _operator_property_names(operator) -> set[str] | None:
    try:
        return {prop.identifier for prop in operator.get_rna_type().properties}
    except Exception:
        return None


def _mmd_import_kwargs(path: Path, scale: float) -> dict:
    """Build import_model arguments compatible with MMD Tools 2.x and 4.x.

    MMD Tools 2.10 spells the IK option ``fix_IK_links`` while newer versions
    spell it ``fix_ik_links``.  Older releases can also lack newer options, so
    filter by the operator's actual RNA properties instead of hard-coding one
    version.
    """
    kwargs = {
        'filepath': str(path),
        'scale': scale,
        'types': {'MESH', 'ARMATURE', 'MORPHS', 'DISPLAY'},
        'clean_model': False,
        'remove_doubles': False,
        'rename_bones': False,
        'ik_loop_factor': 1,
        'log_level': 'ERROR',
    }
    properties = _operator_property_names(bpy.ops.mmd_tools.import_model)
    if properties is None:
        # Legacy fallback: Blender 3.6 / MMD Tools 2.x.
        kwargs['fix_IK_links'] = True
        return kwargs

    kwargs = {key: value for key, value in kwargs.items() if key in properties}
    for fix_name in ('fix_ik_links', 'fix_IK_links'):
        if fix_name in properties:
            kwargs[fix_name] = True
            break
    return kwargs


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
        default=False,
        description='默认保持 KKBP 原始睁眼网格，与 MMD Tools / KKBP Importer 直接导入一致；需要额外烘焙“デフォルト”眼部开合时再开启')
    apply_masks: BoolProperty(
        name='应用透明遮罩',
        default=True,
        description='开启时按游戏 AM 遮罩裁掉被服装遮住的身体/衣物区域（防穿模）；关闭时使用 pre_light 完整贴图，不裁切透明遮罩')
    preserve_extras: BoolProperty(
        name='保留裙子/配饰骨骼',
        default=True,
        description='保留 KKBP 的裙子链 cf_j_sk_*、配饰链 acs_*/N_move/ca_slot 及其锚点，并让对应顶点权重继续由这些骨骼驱动；关闭则合并到标准骨骼（旧行为）')
    clean_custom_normals: BoolProperty(
        name='清理自定义拆分法向',
        default=False,
        description='可选：导入预览后删除 MMD Tools 的 Custom Split Normals；默认保留源 PMX 法线，与 KKBP Importer 导入一致')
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
        # A failed retry must not display the previous conversion as its result.
        p.result = ''
        p.summary = ''
        p.notice = ''
        p.armature = None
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
            destination = output_root / f'{label}_{stamp}_{datetime.now():%f}'

        win = getattr(context, 'window', None)
        if win:
            win.cursor_set('WAIT')
        try:
            path, report = Converter(
                source, destination, outfit=p.outfit, a_pose=p.a_pose, scale=p.scale,
                eye_default=p.eye_default, apply_masks=p.apply_masks,
                face_shape=True, preserve_extras=p.preserve_extras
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
                **_mmd_import_kwargs(path, 1.0 / max(p.scale, 0.001))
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

        # PMX/MMD Tools imports source normals as custom split normals.  After
        # the face-shape bake those normals can shade the face much brighter
        # than the surrounding mesh, so regenerate them for the preview.
        if p.clean_custom_normals:
            self._clear_preview_custom_normals(context, created)

        # The game's transparent face overlay (mf_m_primmaterial) carries its
        # cutout in the texture alpha channel.  MMD Tools' default shader does
        # not use it for opacity, so keep the mesh but give the preview an
        # alpha-cutout material instead of deleting the polygons.
        self._fix_preview_transparent_overlays(created)

        bpy.ops.object.select_all(action='DESELECT')
        arm.select_set(True)
        context.view_layer.objects.active = arm
        p.armature = arm
        self.report({'INFO'}, f'已生成 PMX 并导入 Blender：{path}')

    @staticmethod
    def _clear_preview_custom_normals(context, objects):
        for ob in objects:
            if ob.type != 'MESH' or not getattr(ob.data, 'has_custom_normals', False):
                continue
            try:
                bpy.ops.object.select_all(action='DESELECT')
                ob.select_set(True)
                context.view_layer.objects.active = ob
                bpy.ops.mesh.customdata_custom_splitnormals_clear()
            except Exception:
                traceback.print_exc()

    @staticmethod
    def _fix_preview_transparent_overlays(objects):
        fixed = set()
        for ob in objects:
            if ob.type != 'MESH':
                continue
            for slot in ob.material_slots:
                mat = slot.material
                if mat is None or mat.name in fixed:
                    continue
                if 'primmaterial' not in mat.name.lower():
                    continue
                if not mat.use_nodes or mat.node_tree is None:
                    continue
                tree = mat.node_tree
                image = None
                base = tree.nodes.get('mmd_base_tex')
                if base is not None and base.type == 'TEX_IMAGE' and base.image is not None:
                    image = base.image
                if image is None:
                    for node in tree.nodes:
                        if node.type == 'TEX_IMAGE' and node.image is not None:
                            if 'toon' not in node.name.lower():
                                image = node.image
                                break
                if image is None:
                    continue

                tree.nodes.clear()
                texture = tree.nodes.new('ShaderNodeTexImage')
                texture.image = image
                bsdf = tree.nodes.new('ShaderNodeBsdfPrincipled')
                output = tree.nodes.new('ShaderNodeOutputMaterial')
                tree.links.new(texture.outputs['Color'], bsdf.inputs['Base Color'])
                tree.links.new(texture.outputs['Alpha'], bsdf.inputs['Alpha'])
                tree.links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
                for attr, value in (
                    ('blend_method', 'CLIP'),
                    ('surface_render_method', 'DITHERED'),
                    ('alpha_threshold', 0.5),
                    ('use_backface_culling', False),
                ):
                    if not hasattr(mat, attr):
                        continue
                    try:
                        setattr(mat, attr, value)
                    except Exception:
                        traceback.print_exc()
                fixed.add(mat.name)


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
        box.label(text='脸型/体型：自动按 KKBP Importer 匹配', icon='INFO')
        box.prop(p, 'preserve_extras')
        box.prop(p, 'clean_custom_normals')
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
            warn.label(text='Blender 4.2+ 用 MMD Tools 4.5+ 扩展；3.6 用 2.10.2', icon='NONE')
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
        box.label(text='转换内容', icon='INFO')
        box.label(text='· MMD 标准骨骼和头发骨骼，可保留裙子与配饰骨骼')
        box.label(text='· 骨骼指向按标准 PMX 参考模型设置')
        box.label(text='· T-pose → A-pose（默认 37.5°）')
        box.label(text='· 四肢 IK / 腕捩 / 肩P / 両目')
        box.label(text='· 日文形态键：まばたき、あいうえお 等')
        box.label(text='· 贴图复制与服装透明遮罩')
        box.label(text='转换完成后即可将 model.pmx 直接拖入 MMD', icon='INFO')
        layout.label(text=f'KKtoMMD Bridge {CORE_VERSION} · Blender 3.6–5.3')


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
