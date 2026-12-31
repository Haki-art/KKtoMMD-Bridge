# KKtoMMD Bridge

KKtoMMD Bridge 是一款 Blender 插件。选中从恋活（Koikatsu）导出的 KKBP 角色文件夹，就能一键生成 MMD 可用的 PMX 2.0 模型，并在 Blender 中预览。

[下载最新版](https://github.com/Haki-art/KKtoMMD-Bridge/releases/latest) · [历史版本与更新说明](https://github.com/Haki-art/KKtoMMD-Bridge/releases)

## 安装

1. **游戏端**　通过 BepInEx 在恋活中安装并启用 [KKBP Exporter 5.0](https://gitgoon.dev/kkbp-dev/KKBP_Exporter/releases/tag/5.0)，用于从游戏中导出角色。
2. **Blender 端**　支持 Blender 3.6 LTS 至 5.3。从发布页下载 `KKtoMMD_Bridge-*.zip`，打开「编辑 → 偏好设置 → 插件」，选择「安装」或「从磁盘安装」，直接选中 ZIP 并启用 **KKtoMMD Bridge**。

如果需要在 Blender 中预览，请安装对应版本的 **MMD Tools**。只生成 PMX 时可以跳过这一步。

| Blender 版本 | MMD Tools |
| --- | --- |
| 3.6 LTS | 2.10.2（传统插件） |
| 4.0 / 4.1 | 兼容的旧版传统插件 |
| 4.2–5.3 | 4.5.14 或更高版本（扩展），请先禁用旧版 2.x |

## 转换角色

1. 在恋活中用 KKBP Exporter 导出角色。
2. 在 Blender 的 3D 视图按 `N`，打开 **KKtoMMD Bridge** 标签页。
3. 在 **KKBP 导出目录** 中选择角色根目录。该目录下应有 `model.pmx` 文件和 `Outfit 00` 等服装文件夹。
4. 点击 **一键转换为 PMX 并导入**。默认使用第一套服装。如果只需生成文件，可在转换前取消勾选 **转换后在 Blender 中导入预览**。
5. 转换完成后，点击 **打开输出目录**，将生成的 `model.pmx` 拖入 MMD。

**输出根目录** 留空时，插件会在角色文件夹旁创建 `KKtoMMD_Bridge_Output`。每次转换都会生成一个新文件夹，包含模型、`tex/` 贴图和 `report.json` 转换报告。移动模型时请一并保留贴图文件夹。

## 使用提示

- 插件自动匹配脸型和体型，生成 MMD 标准骨骼和表情形态键。头发骨骼会保留，裙子和配饰骨骼默认保留，可在面板中关闭。
- 插件不生成物理刚体和关节，也不负责导入 VMD 动作。
- 升级后，请用原 KKBP 导出目录重新转换。已有 PMX 和手动修改的内容不会自动更新。
