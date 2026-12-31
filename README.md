# KKtoMMD Bridge

KKtoMMD Bridge 是一个 Blender 插件，用于把 Koikatsu KKBP Exporter 导出的角色目录一键直接转换为 MMD 可用的 PMX，并在 Blender 中导入预览。

本仓库只保留源代码。版本更新、更新说明和压缩包下载统一放在 GitHub Releases：

<https://github.com/Haki-art/KKtoMMD-Bridge/releases/>

## 2.0.0 的动作与表情修复

**旧 PMX 需要重新转换。** 安装后保存工程并重启 Blender，选择原 KKBP 导出目录，输出到新目录。用新 PMX 重新加载原 VMD，无需修改动作文件。旧 PMX、已绑定旧模型的工程和手工改模内容不会自动迁移。

- **脚踝翻转**　沿脚踝到脚尖的方向延长过短的脚尖 IK 控制距离，并根据腿长和原距离限制延伸量。脚尖单链 IK 使用 3 次迭代，腿部 IK 保持 200 次。脚踝、脚尖关节和脚部蒙皮位置保持不变。
- **闭眼露瞳**　按每只眼睛的形状计算闭眼时的后移量，虹膜和眼白一起移动。支持 `まばたき`、`笑い`、`ぎゅっ`、`ウィンク`、`ウィンク右`，单眼键只给对应侧添加补偿。在 `report.json` 的 `eye_geometry` 中可以查看每一侧的 `closing_depth` 和 `squeeze_depth`，单位为 PMX 模型单位。
- **腰部反向旋转**　`腰キャンセル左` 与 `腰キャンセル右` 仍以 `下半身` 为父骨，并以 −1 倍继承 `腰` 的旋转，避免腿部多跟随一次腰部扭转。

## 前置依赖（必须安装 KKBP）

本插件不包含 KKBP，也不能代替 KKBP 的导出功能。使用前必须先下载并安装原版 **KKBP Exporter**：

- 原项目地址：<https://gitgoon.dev/kkbp-dev/KKBP_Exporter>
- KKBP Exporter 5.0 发布页：<https://gitgoon.dev/kkbp-dev/KKBP_Exporter/releases/tag/5.0>

KKBP Exporter 是 Koikatsu 的 BepInEx 插件，原作者为 MediaMoots。需要先在 Koikatsu 中安装并启用 KKBP Exporter，导出角色目录；KKtoMMD Bridge 只负责把已导出的目录转换为 PMX，不会修改游戏，也不会代替 KKBP。

## 主要功能

- 读取 KKBP 角色根目录，生成 PMX 2.0 并复制贴图
- 以 92 根 MMD 标准骨骼为基础；额外保留裙子链 `cf_j_sk_*`、配饰链 `acs_*`/`N_move`/`N_chouisei`/`ca_slot*` 及其锚点，对应顶点权重继续由这些骨骼驱动；**所有头发骨骼链**（包括 N_move/ca_slot 下 root/joint 形式的配饰头发）完整保留
- **胸部骨骼单独保留**：按参考 PMX 的胸部命名，KK 的三段胸部命名为 `左胸01` / `左胸02` / `左胸03`、`右胸01` / `右胸02` / `右胸03`，乳头端为 `左胸先` / `右胸先`；`cf_s_bust01..03` 与 `cf_s_bnip*` 的权重直接映射到这些骨骼，不再合并到 `上半身2`
- 其他 `cf_*` 皮肤、脸型辅助骨仍会合并到标准骨骼
- 修正 Asuna 等角色的 `cf_m_hair_f_ryl_*` 前发材质：其 pre_light 贴图带暗色/透明卡片，直接作为 MMD 贴图会导致前发消失；现在这类头发使用源材质 diffuse 颜色并保持不透明
- 可在面板关闭“保留裙子/配饰骨骼”，关闭后不再保留裙子和配饰链；头发骨骼链仍始终保留
- 配饰槽下的 `cf_acs_*` 骨骼（包括经头发骨连接的蝴蝶结）可保留原名和父子关系。遇到此类骨骼无需关闭“保留裙子/配饰骨骼”
- 插件在临时目录中回读并校验 PMX 和贴图，写完 `report.json` 后才生成正式结果目录。转换失败会清空面板上一次的完成信息，保留以前导出的文件
- 标准骨骼指向、局部轴、IK、扭转辅助骨和肩部辅助骨按参考 PMX 设置
- 按肩、肘、腕的相对位置分配手臂和衣袖的捩骨权重。左右各有 `腕捩`、`手捩` 两根主骨和各自的 1–3 号辅助骨，辅助骨分别继承 25%、50%、75% 的旋转
- T-pose 转换为 A-pose，默认手臂角度 37.5°
- 保留 VMD 使用的主骨骼，可播放含 `両目/左目/右目` 的动作
- 默认保留睁眼姿态和源 PMX 法线，按眼白曲面校正虹膜位置。可手动开启“匹配游戏默认眼形”或“清理自定义拆分法向”
- **脸型/体型固定按 KKBP Importer 9.x 的导入方式还原（常驻启用，无需勾选）**：先用 `KK_EditBoneInfo.json` 恢复骨骼休息矩阵，再把 `KK_FinalBoneInfo.json` 的 **局部 `scale`** 作为姿态骨骼缩放，最后按 Armature 蒙皮烘焙。不是拿 `FinalBoneInfo` 的世界缩放/旋转另算一套
- 验证时用 MMD Tools 导入源 PMX、套用同一组 Edit/Final 骨骼矩阵与姿态缩放生成独立参考网格；圣娅/美代的脸部包围盒和轮廓与 KKBP Importer 参考一致
- 保留游戏专用的透明脸部叠层材质（如 `mf_m_primmaterial`），按贴图 alpha 透明显示，不删除面片
- 导入预览时默认保留源 PMX 的 Custom Split Normals（与 KKBP Importer 一致）；需要时可手动开启“清理自定义拆分法向”
- 头发/服装等材质保持 MMD 中性默认值（反射 0/0/0、环境色 0.5/0.5/0.5）；脸部、身体和眉毛会读取角色卡中的 `skinMainColor`/`skinSubColor`、`eyebrowColor`，避免脸部泛白
- 生成 29 个日文形态键，包括眼部、嘴部和眉毛表情
- 修复口型牙齿：全部口型隐藏下排牙齿，`う/お/▲` 隐藏上排牙齿
- 素体网格始终保持完整（不再删除被长袖遮住的身体手臂面）；可自由勾选是否应用服装/身体透明遮罩：关闭时使用 `pre_light` 完整贴图、不裁掉任何身体区域；开启时按防穿模遮罩隐藏被服装遮住的身体区域
- 处理贴图和材质
- 支持在 Blender 中自动导入转换结果并预览

## 使用环境

- **Blender 3.6 LTS – 5.3**
  - 当前 Release 统一提供传统插件包 `KKtoMMD_Bridge-2.0.0.zip`
- **MMD Tools**
  - Blender 3.6：MMD Tools 2.10.2（传统插件）
  - Blender 4.2 – 5.3：MMD Tools 4.5.14 或更新版本（扩展）
  - 插件会自动尝试启用已安装的传统版或扩展版 MMD Tools
- [KKBP Exporter](https://gitgoon.dev/kkbp-dev/KKBP_Exporter) 5.00（游戏侧必需插件）

2.0.0 的动作与表情验证使用 Blender 3.6.9 和 MMD Tools 2.10.2。旧版曾在 Blender 4.2.0、4.5.18、5.3.1 搭配 MMD Tools 4.5.14 验证转换和预览，也在独立 MMD 9.32 验证过 PMX 与 VMD 载入。这些环境尚未复测 2.0.0。

Blender 4.2+ 如果之前启用过 MMD Tools 2.x，请先禁用或卸载旧版，再启用 4.5.14 扩展。插件会优先使用已安装的扩展版。Blender 4.0/4.1 如需预览导入，请使用兼容的旧版 MMD Tools，或关闭“转换后在 Blender 中导入预览”。

## 安装与使用

1. 从 [Releases](https://github.com/Haki-art/KKtoMMD-Bridge/releases/) 下载 `KKtoMMD_Bridge-2.0.0.zip`。
2. 在 `编辑 → 偏好设置 → 插件 → 安装` 中选择该 ZIP，并启用 **KKtoMMD Bridge**；Blender 3.6–5.3 均使用这一传统安装方式。
3. 安装并启用 **MMD Tools**（3.6 用 2.10.2；4.2+ 用 4.5.14+）。
4. 在 3D 视图按 `N`，打开 **KKtoMMD Bridge** 标签页。
5. 选择 KKBP 导出的角色根目录，点击转换。
6. 输出默认生成在导出目录旁的 `KKtoMMD_Bridge_Output` 下；也可以指定其他输出目录。

转换结果包含 `model.pmx`、`tex/` 和 `report.json`。生成的 `model.pmx` 可以直接拖入 MMD。

升级后，请用原 KKBP 导出目录重新转换角色。已有 PMX 不会自动更新。可在 `report.json` 的 `twist_weighted_vertices` 中查看写入 PMX 后每根捩骨直接绑定的顶点数。正常双臂模型的 16 项都应大于 0，具体数量随网格和服装变化。

## 仓库结构

- `kktommdbridge/`：不依赖 Blender 的 PMX 读取、骨骼映射和转换核心
- `addon/kktommdbridge/`：Blender 插件本体
  - `blender_manifest.toml`：Blender 4.2+ 扩展清单（源码保留，当前 Release 不发布扩展包）
- `tools/`：开发和验证脚本
  - `build_addon_packages.py`：生成传统插件包和扩展包（当前 Release 只上传传统包）
  - 运行 `python tools/test_arm_twist.py` 可用合成骨架检查手臂权重、左右对称和 PMX 写入回读，无需游戏或 Blender
  - 运行 `python tools/test_accessories.py` 可检查配饰链的识别、权重、开关及 PMX 回读校验
  - 运行 `python tools/test_motion_fixes.py` 可检查腰部旋转付与、脚尖 IK、双眼闭合、左右单眼隔离及模型缩放
  - 运行 `python tools/inspect_motion_fixes.py model.pmx` 可只读检查本插件 2.0.0 导出的双腿、腰部和五个闭眼键，输出 JSON。脚本直接读取 PMX，缺少预期结构时以非零状态退出。实际遮挡和动作连续性仍需回放确认
  - 运行 `python tools/inspect_twist_helpers.py model.pmx` 可检查实际网格使用的 16 根捩骨。缺骨或没有绑定顶点时，脚本以非零状态退出
- `README.md`：项目说明

### 在 Blender 3.6 中复查动作和表情

用 MMD Tools 同时选中网格和骨架，保持骨架为活动对象。按 PMX 日文骨名映射，用相同的模型和动作缩放（本轮均为 0.08），留白设为 0，关闭 NLA 和姿态模式。VMD 从第 0 帧开始，Blender 对应帧号加 1。使用相同动作检查转换结果和对照 PMX。

- 在快速抬脚、转脚的相邻帧检查脚踝和鞋尖。骨骼旋转和前脚掌网格都应连续。特殊鞋型和不同身高的模型仍需单独检查贴地效果。
- 分别将眨眼键设为 0、0.5 和 1，再检查左右单眨与转动视线。半闭时确认虹膜没有提前被眼白盖住。
- 单独旋转 `腰`，检查两根腰部抵消骨的最终朝向。再单独旋转 `下半身`，确认抵消骨仍随父骨旋转。

### 对照手臂捩骨权重

在仓库根目录运行以下命令，按实际路径和材质名替换参数。脚本只读取模型。

```bash
python tools/inspect_twist_helpers.py model.pmx --reference reference.pmx --skin cf_m_body --reference-skin Skin Arm
```

脚本按肩到肘、肘到腕的相对位置分别比较左右臂。主捩骨按 100% 计，辅助骨按各自的旋转付与比例计。脚本在两段骨长的 20%–80% 区间内，按对照模型的皮肤截面插值，输出匹配顶点数和有效捩转权重的平均绝对差（百分点）。不同网格的顶点数和位置会有差异，仍需用动作检查肘部、袖口和手腕。

## 已知限制

- 不生成物理刚体和关节。
- 裙子链、配饰链和胸部分段骨骼已保留；其他 `cf_s_*`/`cf_d_*` 皮肤辅助骨仍没有独立骨骼，权重会合并到最近的 MMD 标准骨。
- 不包含 VMD 导入功能；VMD 仅用于验证模型兼容性。
- Blender 4.0/4.1 可以使用传统插件包进行转换，但不在本版本 MMD Tools 4.5 扩展的预览导入支持范围内。
- 使用 KKBP 的 `pre_light` 贴图时，不同角色的明暗细节可能略有差异。
