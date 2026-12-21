# KKtoMMD Bridge

KKtoMMD Bridge 是一个 Blender 插件，用于把 Koikatsu KKBP Exporter 导出的角色目录一键直接转换为 MMD 可用的 PMX，并在 Blender 中导入预览。

本仓库只保留源代码。版本更新、更新说明和压缩包下载统一放在 GitHub Releases：

<https://github.com/Haki-art/KKtoMMD-Bridge/releases/>

## 前置依赖（必须安装 KKBP）

本插件不包含 KKBP，也不能代替 KKBP 的导出功能。使用前必须先下载并安装原版 **KKBP Exporter**：

- 原项目地址：<https://gitgoon.dev/kkbp-dev/KKBP_Exporter>
- KKBP Exporter 5.0 发布页：<https://gitgoon.dev/kkbp-dev/KKBP_Exporter/releases/tag/5.0>

KKBP Exporter 是 Koikatsu 的 BepInEx 插件，原作者为 MediaMoots。需要先在 Koikatsu 中安装并启用 KKBP Exporter，导出角色目录；KKtoMMD Bridge 只负责把已导出的目录转换为 PMX，不会修改游戏，也不会代替 KKBP。

## 主要功能

- 读取 KKBP 角色根目录，生成 PMX 2.0 并复制贴图
- 以 92 根 MMD 标准骨骼为基础；角色若使用饰品栏头发，会额外保留其头发骨骼链，并烘焙饰品根骨骼及 N_move 附件缩放
- 普通角色仍不包含 `cf_*` 皮肤、裙摆、胸部、配饰杂骨；饰品栏头发链保留在 `頭` 下
- 标准骨骼指向、局部轴、IK、扭转辅助骨和肩部辅助骨按参考 PMX 设置
- T-pose 转换为 A-pose，默认手臂角度 37.5°
- 保留 VMD 使用的主骨骼，可播放含 `両目/左目/右目` 的动作
- 可通过“匹配游戏默认眼形”读取 `KK_BlendShapeInfo.json` 的“デフォルト”眼部开合，烘焙到初始形态，并反向补偿所有眼部形态键，避免眨眼或表情闭眼过头
- 所有材质统一使用 MMD 材质面板的漫反射 1/1/1、反射 0/0/0、环境色 0.5/0.5/0.5，避免模型整体偏灰
- 生成 29 个日文形态键，包括眼部、嘴部和眉毛表情
- 修复口型牙齿：全部口型隐藏下排牙齿，`う/お/▲` 隐藏上排牙齿
- 可自由勾选是否应用服装/身体透明遮罩：关闭时使用 `pre_light` 完整贴图，不裁掉被服装遮住的身体区域（可能穿模）；开启时保留原有防穿模遮罩
- 处理贴图和材质
- 支持在 Blender 中自动导入转换结果并预览

## 使用环境

- Blender 3.6
- MMD Tools 2.10.2
- [KKBP Exporter](https://gitgoon.dev/kkbp-dev/KKBP_Exporter) 5.00（游戏侧必需插件）
- 已在实际 MMD 9.32 中验证 PMX 和 VMD 载入

## 安装与使用

1. 从 [Releases](https://github.com/Haki-art/KKtoMMD-Bridge/releases/) 下载最新的 `KKtoMMD_Bridge-*.zip`。
2. 在 Blender 3.6 的 `编辑 → 偏好设置 → 插件` 中安装该 ZIP，并启用 **KKtoMMD Bridge**。
3. 在 3D 视图按 `N`，打开 **KKtoMMD Bridge** 标签页。
4. 选择 KKBP 导出的角色根目录，点击转换。
5. 输出默认生成在导出目录旁的 `KKtoMMD_Bridge_Output` 下；也可以指定其他输出目录。

转换结果包含 `model.pmx`、`tex/` 和 `report.json`。生成的 `model.pmx` 可以直接拖入 MMD。

## 仓库结构

- `kktommdbridge/`：不依赖 Blender 的 PMX 读取、骨骼映射和转换核心
- `addon/kktommdbridge/`：Blender 插件本体
- `tools/`：开发和验证脚本
- `README.md`：项目说明

## 已知限制

- 不生成物理刚体和关节。
- 除饰品栏头发外，裙摆、胸部和其他配饰仍没有独立骨骼，权重会合并到最近的 MMD 标准骨。
- 不包含 VMD 导入功能；VMD 仅用于验证模型兼容性。
- Blender 4.x 未作为正式验证环境。
- 使用 KKBP 的 `pre_light` 贴图时，不同角色的明暗细节可能略有差异。
