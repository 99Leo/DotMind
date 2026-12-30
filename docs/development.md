# 从源码构建 DotMind

[项目首页](../README.md) · [使用指南](guide.md)

## 目录结构

| 路径 | 用途 |
| --- | --- |
| [desktop/](../desktop/) | C#、WinForms 和 WebView2。管理窗口、内嵌资源、进程生命周期和文件下载。 |
| [frontend/](../frontend/) | Vue 3 与 TypeScript。`components/` 包含项目库、编辑器和设置界面，`utils/` 包含布局、树操作和导入导出逻辑。 |
| [backend/](../backend/) | Python 与 Flask。负责工作区存储、附件、资料搜索、模型下载和推理。 |
| [scripts/](../scripts/) | 准备项目内的工具与依赖，编译前端，将运行组件和应用资源打包到可执行文件。 |
| [tests/](../tests/) | Python、Node.js、PowerShell 测试及 C# 桌面集成测试。 |
| [examples/](../examples/) | 可直接导入的示例项目。 |
| [docs/](./) | 操作指南、开发说明和界面截图。 |

## 首次构建

在 Windows 10 或 11 x64 上使用 Windows PowerShell 5.1。系统需要 .NET Framework 4.8 的 C# 编译器。启动应用和桌面测试还需要 Microsoft Edge WebView2 运行时。

下载或克隆源码后，在含有 `README.md` 的根目录执行以下命令。首次构建需要联网，并要求当前目录可写。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

[构建脚本](../scripts/build.ps1)会在 `tools-local/` 中准备 Python 3.12.10、Node.js 22.22.3 和 WebView2 SDK，用 [requirements.txt](../backend/requirements.txt) 安装后端依赖，按 [package-lock.json](../frontend/package-lock.json) 安装前端依赖。无需全局安装 npm。再次运行时会复用已就绪的工具和未变化的构建结果。

构建完成后，双击根目录的 `DotMind.exe`。桌面窗口通过匿名管道与内置 Python 进程通信，编辑器页面和 API 请求均在应用内处理，无需启动本地服务器。本地推理模型由用户按需下载。

## 验证改动

修改程序后先重新构建，再运行[测试脚本](../scripts/test.ps1)。默认运行 Python 和前端单元测试，并检查工具安装、依赖缓存和下载源选择。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

需要验证打包后的窗口时，使用下列命令运行完整测试。桌面测试需要可交互的 Windows 桌面。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1 -Desktop
```

桌面测试将可执行文件复制到临时目录，检查导图创建、媒体拖放、播放、全屏、导入导出、保存和重启。模型下载控制及 AI 调用使用模拟响应，无需 API 密钥或实际模型权重。

## 提交与发布

- 提交程序源码、构建脚本、依赖清单和锁文件、测试、文档以及明确用于公开的示例。
- `draft/` 含个人导图、媒体和设置。`data/`、`models/`、`tools-local/`、虚拟环境、`node_modules/` 和 `frontend/dist/` 保留在本地，具体规则见 [.gitignore](../.gitignore)。
- 发布前检查暂存文件和提交历史。不要在示例、截图、日志或配置文件中包含真实密钥、代理凭据和私人资料。
- 将 `DotMind.exe` 单独作为 GitHub Release 的附件发布。源码仓库无需保存编译结果，发布时也无需附带个人工作区和模型目录。
