# DotMind

DotMind 是一款面向 Windows 的桌面思维导图编辑器。你可以在导图和大纲之间切换，把照片、录音和视频放进主题。项目自动保存在本机，无需注册账号，离线也能编辑。

**[下载 DotMind.exe（Windows x64，13.2 MiB）](https://github.com/99Leo/DotMind/releases/download/v0.1.0-beta.2/DotMind.exe)** · [v0.1.0-beta.2 发布说明与校验值](https://github.com/99Leo/DotMind/releases/tag/v0.1.0-beta.2)

> [!IMPORTANT]
> **当前版本为测试版（Beta）。** 程序尚未进行数字签名。升级前请关闭应用，备份完整的 `draft/` 文件夹。

[快速开始](#快速开始) · [示例导图](examples/photo-walk.json) · [使用指南](docs/guide.md) · [开发文档](docs/development.md)

![使用 DotMind 规划周末城市摄影，分支包括沿河路线、拍摄主题、出发准备和回家整理](docs/images/editor.png)

## 主要功能

- **项目管理**　从空白导图或[快速开始模板](docs/guide.md#快速开始模板)开始，在「我的项目」中搜索、排序、复制和重命名项目。
- **导图与大纲**　两种视图编辑同一份内容。支持思维导图、向左或向右展开的逻辑图和组织结构图。
- **主题编辑**　拖动主题移动整条分支，折叠暂时不用的内容，或在项目之间复制分支。
- **多媒体**　将图片、音频或视频拖到主题上。拖动图片右下角调整大小，双击放大查看。音视频可在主题内播放、暂停和拖动进度条，视频支持全屏。
- **文件交换**　支持导入和导出 DotMind JSON 与 Markdown。JSON 保留布局、配色和附件，Markdown 适合分享文字大纲。

## 快速开始

运行环境为 Windows 10 或 11 x64、.NET Framework 4.8 和 Microsoft Edge WebView2 运行时。

### 获取并启动

从[发布页面](https://github.com/99Leo/DotMind/releases/tag/v0.1.0-beta.2)下载 `DotMind.exe`，放入可写入的文件夹，双击即可打开。首次启动会自动解压运行组件，无需单独安装 Python 或 Node.js。

### 从源码构建（可选）

在 Windows PowerShell 中执行以下命令。首次构建需要联网，脚本会自动准备依赖。

```powershell
git clone https://github.com/99Leo/DotMind.git
cd DotMind
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

构建完成后，双击仓库根目录下的 `DotMind.exe`。

### 打开第一张导图

1. 在首页选择「导入项目 → 导入 JSON」，打开 [`examples/photo-walk.json`](examples/photo-walk.json)，点击「导入并打开」。也可以选择「新建项目」从空白导图开始。
2. 选中「拍摄主题」，按 `Tab` 添加子主题，输入「拍摄桥下的倒影」，按 `Enter` 确认。选中已有的非中心主题时，按 `Enter` 可添加同级主题。
3. 将一张照片拖到新主题上。等顶部显示「已保存」后，点击左上角「我的项目」，即可在项目库中找到这张导图。

更多操作见[使用指南](docs/guide.md)和[快捷键列表](docs/guide.md#选中主题后的快捷键)。

## 数据与备份

每个项目在应用旁的 `draft/` 下有独立文件夹。例如，给示例导图添加照片后，项目目录包含以下内容。

```text
draft/
├── .workspace.json
└── 周末城市摄影/
    ├── project.json
    └── media/
```

| 需求 | 操作 |
| --- | --- |
| 备份整个项目库 | 关闭应用，复制完整的 `draft/`，包括隐藏的 `.workspace.json` 和各项目的 `media/`。 |
| 转移单个项目 | 在编辑器中选择「导出 → 导出为 JSON」，在目标电脑上导入该文件。单独复制 `project.json` 会遗漏附件。 |
| 分享文字大纲 | 选择「导出 → 导出为 Markdown」。 |

有关存储位置和恢复步骤，请参阅[数据文件](docs/guide.md#数据文件)。

## 开发与测试

完成构建后，在仓库根目录运行测试。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

如需验证打包后的桌面应用，请在命令末尾加上 `-Desktop`。项目结构、构建依赖和测试范围见[开发文档](docs/development.md)。

## 问题反馈

请通过 [GitHub Issues](https://github.com/99Leo/DotMind/issues) 提交问题，附上 Windows 版本、复现步骤、预期结果和实际表现。提交截图或示例文件前，请移除个人信息。
