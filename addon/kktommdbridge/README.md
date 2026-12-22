# KKtoMMD Bridge

KKtoMMD Bridge 是一个 Blender 3.6–5.3 插件，用于把 Koikatsu KKBP Exporter 导出的角色目录转换为 MMD 可用的 PMX，并在 Blender 中自动导入预览。

## 前置依赖（必须安装 KKBP）

本插件不包含 KKBP，也不能代替 KKBP 的导出功能。使用前必须先下载并安装原版 **KKBP Exporter**：

- 原项目地址：<https://gitgoon.dev/kkbp-dev/KKBP_Exporter>
- KKBP Exporter 5.0 发布页：<https://gitgoon.dev/kkbp-dev/KKBP_Exporter/releases/tag/5.0>

KKBP Exporter 是 Koikatsu 的 BepInEx 插件，原作者为 MediaMoots。需要先在游戏中安装并启用 KKBP Exporter，导出角色目录后，再在 Blender 中使用本插件。

## 功能

- 一键完成 KKBP 导出目录到 PMX 的转换
- 保留 92 根 MMD 标准骨骼和标准辅助骨
- 额外保留裙子链 `cf_j_sk_*`、配饰链 `acs_*`/`N_move`/`N_chouisei`/`ca_slot*` 及其锚点；对应裙子/配饰顶点权重继续由这些骨骼驱动（可在面板关闭）
- 饰品栏头发额外保留头发骨骼链，并烘焙饰品根骨骼及 N_move 附件缩放
- 设置 T-pose 到 A-pose、IK、骨骼局部轴和旋转付与
- 生成 29 个日文形态键，并处理口型牙齿
- 默认保持源 PMX 的睁眼网格与法线；可选手动烘焙游戏默认眼形
- 按 KKBP Importer 9.x 的方式还原脸型：`KK_EditBoneInfo` 骨骼休息矩阵 + `KK_FinalBoneInfo` 局部姿态缩放，使用 Armature 蒙皮逻辑烘焙
- 脸部/身体读取角色卡 `skinMainColor`/`skinSubColor`，眉毛读取 `eyebrowColor`，避免脸部泛白
- 保留透明脸部叠层材质，并按贴图 alpha 透明显示；不删除面片
- 默认保留源 PMX 的 Custom Split Normals（与 KKBP Importer 一致）；需要时可手动开启清理
- 头发/服装等材质使用 MMD 中性默认值（反射 0、环境色 0.5）
- 复制贴图并处理服装透明遮罩；可勾选关闭遮罩，使用 `pre_light` 完整贴图
- 转换后可使用 MMD Tools 在 Blender 中检查模型
- 生成的 PMX 已验证可在 MMD 9.32 中载入并播放 VMD

## 安装

1. Blender 3.6–5.3 统一使用当前 Release 的传统插件包：在 `编辑 → 偏好设置 → 插件 → 安装` 中选择 `KKtoMMD_Bridge-1.18.0.zip`。
2. 启用 **KKtoMMD Bridge**。
3. 安装并启用 MMD Tools：
   - Blender 3.6 使用 MMD Tools 2.10.2（传统插件）。
   - Blender 4.2+ 使用 MMD Tools 4.5.14 或更新版本（扩展）。如果之前启用过 MMD Tools 2.x，请先禁用/卸载旧版；插件会优先使用扩展版，并在检测到旧版 2.x 时自动切换。
4. 如果 Blender 之前已经运行，请先完全退出再重新打开。

> 从旧版本升级时直接安装 1.18.0 传统插件包即可。Blender 4.2+ 的扩展清单与构建脚本保留在源码中，但当前 Release 不发布扩展包。

## 使用

1. 在 3D 视图中按 `N`，打开 **KKtoMMD Bridge** 标签页。
2. 选择 KKBP 导出的角色根目录（包含 `model.pmx` 和 `Outfit NN`）。
3. 需要时调整服装编号、A-pose 角度、PMX 比例和输出目录。
4. 点击转换。输出默认位于导出目录旁的 `KKtoMMD_Bridge_Output`。

## 限制

- 不生成物理刚体和关节。
- 裙子/配饰骨骼已保留；胸部和其他 `cf_s_*`/`cf_d_*` 皮肤辅助骨仍没有独立骨骼。
- 不包含 VMD 导入功能。
- Blender 4.0/4.1 可使用传统插件包，但不在当前 MMD Tools 4.5 扩展的预览导入支持范围内。

版本更新、更新说明和 ZIP 下载见 GitHub Releases：

<https://github.com/Haki-art/KKtoMMD-Bridge/releases/>
