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
- 所有头发骨骼链（包括 N_move/ca_slot 下 root/joint 形式的配饰头发）完整保留，并烘焙饰品根骨骼及 N_move 附件缩放
- 配饰槽中的 `cf_acs_*` 骨骼（包括经头发骨连接的蝴蝶结）可正常转换，无需关闭“保留裙子/配饰骨骼”
- 2.0.1 修复了部分配饰槽含 `cf_o_root` 时转换失败的问题。保持“保留裙子/配饰骨骼”开启即可。转换器只跳过已知且没有权重或控制用途的服装物件分支，并在 `report.json` 的 `skipped_clothing_objects` 中记录名单。
- 回读校验通过并写完 `report.json` 后才生成正式结果目录。转换失败会清空面板上一次的完成信息，保留以前导出的文件
- 胸部骨骼单独保留：`左胸01/02/03`、`右胸01/02/03`，乳头端 `左胸先`/`右胸先`；`cf_s_bust*`/`cf_s_bnip*` 权重映射到对应骨骼，不再合并到 `上半身2`
- 修正 `cf_m_hair_f_ryl_*` 前发材质：不再把带透明卡片的暗色 pre_light 贴图直接当作 MMD 贴图，改用源材质 diffuse 颜色，前发正常显示
- 设置 T-pose 到 A-pose、IK、骨骼局部轴和旋转付与
- 按腿长和脚型调整脚尖 IK 控制位置，脚尖单链 IK 使用 3 次迭代，减少动作中脚踝突然翻转
- 为 `腰キャンセル左` 和 `腰キャンセル右` 设置 `腰` 的 −1 倍旋转付与，保留 `下半身` 父级
- 按肩、肘、腕的相对位置为手臂和衣袖分配左右 `腕捩`、`手捩` 及各自的 1–3 号辅助骨权重
- 生成 29 个日文形态键，并处理口型牙齿
- 默认保留睁眼姿态和源 PMX 法线，按眼白曲面校正虹膜位置。可选手动烘焙游戏默认眼形
- 双眼闭合、笑眼、用力闭眼和左右单眨时，虹膜和眼白同步后移，单眨只给对应侧添加补偿。可在 `report.json` 的 `eye_geometry` 下查看 `closing_depth` 和 `squeeze_depth`
- 开启“匹配游戏默认眼形”后，左右单眨可以独立叠加。未被驱动的另一侧保持默认开合度
- 脸型/体型常驻自动匹配：`KK_EditBoneInfo` 骨骼休息矩阵 + `KK_FinalBoneInfo` 局部姿态缩放，使用 Armature 蒙皮逻辑烘焙（无需勾选）
- 脸部/身体读取角色卡 `skinMainColor`/`skinSubColor`，眉毛读取 `eyebrowColor`，避免脸部泛白
- 保留透明脸部叠层材质，并按贴图 alpha 透明显示；不删除面片
- 默认保留源 PMX 的 Custom Split Normals（与 KKBP Importer 一致）；需要时可手动开启清理
- 头发/服装等材质使用 MMD 中性默认值（反射 0、环境色 0.5）
- 素体网格始终完整，不删除长袖下的身体手臂；关闭“应用透明遮罩”时使用 `pre_light` 完整贴图
- 转换后可使用 MMD Tools 在 Blender 中检查模型
- 2.0.0 的动作与表情验证使用 Blender 3.6.9 和 MMD Tools 2.10.2。独立 MMD 9.32 与 Blender 4.x、5.x 的测试记录来自旧版

## 安装

1. 在 `编辑 → 偏好设置 → 插件 → 安装` 中选择传统插件包 `KKtoMMD_Bridge-2.0.1.zip`。
2. 启用 **KKtoMMD Bridge**。
3. 安装并启用 MMD Tools：
   - Blender 3.6 使用 MMD Tools 2.10.2（传统插件）。
   - Blender 4.2+ 使用 MMD Tools 4.5.14 或更新版本（扩展）。如果之前启用过 MMD Tools 2.x，请先禁用/卸载旧版；插件会优先使用扩展版，并在检测到旧版 2.x 时自动切换。
4. 保存工程并重启 Blender。

> 升级后请从原 KKBP 导出目录重新转换角色，在新 PMX 上重新加载原 VMD。已有 PMX、工程和手工改模内容不会自动迁移。建议使用新的输出目录。

## 使用

1. 在 3D 视图中按 `N`，打开 **KKtoMMD Bridge** 标签页。
2. 选择 KKBP 导出的角色根目录（包含 `model.pmx` 和 `Outfit NN`）。
3. 需要时调整服装编号、A-pose 角度、PMX 比例和输出目录。
4. 点击转换。输出默认位于导出目录旁的 `KKtoMMD_Bridge_Output`。

升级后请从原 KKBP 导出目录重新转换，已有 PMX 不会自动更新。可在输出的 `report.json` 里检查 `twist_weighted_vertices`，正常双臂模型的 16 项都应大于 0。

## 限制

- 不生成物理刚体和关节。
- 裙子/配饰和胸部骨骼已保留；其他 `cf_s_*`/`cf_d_*` 皮肤辅助骨仍没有独立骨骼。
- 不包含 VMD 导入功能。
- Blender 4.0/4.1 可使用传统插件包，但不在当前 MMD Tools 4.5 扩展的预览导入支持范围内。

版本更新、更新说明和 ZIP 下载见 GitHub Releases：

<https://github.com/Haki-art/KKtoMMD-Bridge/releases/>
