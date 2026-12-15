# AI兵器谱

[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078D6.svg)](#快速开始)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20(3.12%20recommended)-3776AB.svg)](#从源码运行)

> 本地优先的个人 AI 工具目录 —— 把散落在 Codex、Claude Code、Cursor、Gemini CLI 等工具里的 **Skill、Agent 角色、工作流程与自部署项目** 统一登记、分类、搜索，并可通过本地 MCP 服务检索和安装到任意项目。

<img src="desktop_assets/arsenal.png" width="128" alt="AI兵器谱">

## 特性

- **统一目录**：集中管理 Skill、Agent 角色、项目、安装套装与工作流程，支持分类、搜索词、别名、中文用途、来源路径与实测记录。
- **扫描与导入**：自动扫描常见 AI 客户端目录中的 `SKILL.md`、角色提示词、项目资料，也可从文件、目录或粘贴文本导入。
- **分析 → 审核 → 提交**：AI 补全只生成草稿，由你在「待确认导入」逐条审核后才入库；支持去重、批量改分类、批次查看与撤销。
- **AI 辅助**：兼容 OpenAI Chat Completions 接口，可补全中文用途/分类、整理套装、补全项目启动方案；不配置 AI 也可完整使用本地功能。
- **本地 MCP 服务**：通过 stdio 为 Codex 与 VS Code Copilot 提供 `catalog_search`、`catalog_get`、`catalog_install`，安装不覆盖文件、不执行内容。
- **隐私优先**：纯本地运行、无遥测；API Key 使用 Windows DPAPI 加密，数据目录不进入版本库。

## 快速开始

### 下载发布版

前往 [Releases](../../releases) 页面下载 `AI兵器谱.exe`。这是单文件启动器，内含 Python 与 Tk 运行时，无需另装 Python 或 Node。将其与 `data/` 目录放在同一级运行（`data/` 首次保存时自动创建）。

> 仅支持 Windows 10/11 x64。首次打开为空目录；迁移时先关闭程序，再移动整个项目目录。

### 从源码运行

需要 Windows x64 与带 Tk 的 Python 3.10 及以上（推荐 3.12），无第三方 Python 依赖。

```powershell
# 方式一：双击 Launch.cmd
# 方式二：
py -3.12 Desktop.pyw
```

## 从源码构建 EXE

要求：Windows x64、完整的 CPython 3.12（含 Tk，官方安装包即可）、.NET Framework 4.0 自带的 `csc.exe`。在项目根目录运行：

```powershell
py -3.12 build/windows_release.py
```

生成的 `AI兵器谱.exe` 固定输出到项目根目录（该文件为构建产物，已在 `.gitignore` 中忽略）。

## 使用概览

1. **导入**：「导入目录…」选择 Skills / 安装套装 / Agent 角色 / 自部署项目，或「文件或文字识别…」添加单个文件或文本。
2. **配置 AI（可选）**：在「设置 → AI 设置」填入兼容 OpenAI Chat Completions 的 API 地址与模型名，测试连接后保存。
3. **审核入库**：在「待确认导入」核对名称、描述、中文用途和推荐分类，点击「导入所选」才会写入目录与历史。

完整的导入细则、搜索与对比、分类管理、工作流程、项目实测、MCP 接入与迁移说明，请看 **[docs/使用手册.md](docs/使用手册.md)**。

### 接入 MCP（Codex / VS Code Copilot）

MCP 服务由客户端通过 stdio 启动，无需打开桌面应用。将 `<项目路径>` 替换为本仓库所在目录：

```powershell
codex mcp add personal-tools -- py -3 <项目路径>\catalog_mcp.py --workspace '<你的项目>'
```

VS Code Copilot 则在目标项目的 `.vscode/mcp.json` 中加入：

```json
{
  "servers": {
    "personal-tools": {
      "type": "stdio",
      "command": "py",
      "args": ["-3", "<项目路径>\\catalog_mcp.py", "--workspace", "${workspaceFolder}"]
    }
  }
}
```

## 数据与隐私

- 所有数据保存在本机 `data/` 目录：`catalog.json`（目录）、`desktop-settings.json`（AI 配置，Key 经 DPAPI 加密）、`import-history.json`（导入历史）。**`data/` 已在 `.gitignore` 中忽略，不会进入仓库。**
- 程序不含遥测或云同步；只有你主动点击 AI 分析时，才会把所选资料发送到你配置的 AI 服务。
- 向非本机 HTTP 地址发送 Key 需手动勾选授权；MCP 安装需显式指定 `--workspace`，默认只读。
- 安全模型与漏洞上报方式见 [SECURITY.md](SECURITY.md)。

## 项目结构

```text
.
├── Desktop.pyw             # 桌面版入口
├── Launch.cmd              # 源码启动脚本
├── desktop_ui.py           # Tkinter 界面
├── desktop_core.py         # 目录、导入、AI、归档核心逻辑
├── desktop_search.py       # 本地搜索与任务推荐
├── desktop_compare.py      # 条目并排对比
├── catalog_mcp.py          # 本地 stdio MCP 服务
├── desktop_assets/         # 应用图标与界面图标
├── build/                  # EXE 打包脚本与校验工具
├── docs/                   # 使用手册
├── tests/                  # 单元测试
├── data/                   # 本地数据（不入库，自动创建）
├── LICENSE
├── SECURITY.md
├── CONTRIBUTING.md
├── CHANGELOG.md
└── README.md
```

## 开发与测试

```powershell
# 运行全部单元测试（需要带 Tk 的 Python）
py -3.12 -m unittest discover -s tests -p "test_*.py" -v
```

AI 相关测试使用本机模拟服务与临时目录，不访问真实 AI 服务，也不改动正式 `data/` 数据。贡献流程与环境要求见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

本项目基于 [MIT License](LICENSE) 开源，版权归 © 2026 Num58 所有。
