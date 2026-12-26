# AI兵器谱

[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078D6.svg)](#快速开始)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20(3.12%20recommended)-3776AB.svg)](#从源码运行)

> 本地优先的个人 AI 工具目录与需求助手 —— 把散落在 Codex、Claude Code、Cursor、Gemini CLI 等工具里的 **Skill、Agent 角色、工作流程与自部署项目** 统一登记、分类、搜索；说出目标，就能得到一份可执行方案，并在核对后交给 Codex / VS Code Copilot 使用。

<img src="desktop_assets/arsenal.png" width="128" alt="AI兵器谱">

## 特性

- **统一目录**：集中管理 Skill、Agent 角色、项目、安装套装与工作流程，支持分类、搜索词、别名、中文用途、来源路径与实测记录。
- **扫描与导入**：自动扫描常见 AI 客户端目录中的 `SKILL.md`、角色提示词、项目资料，也可从文件、目录或粘贴文本导入。
- **分析 → 审核 → 提交**：AI 补全只生成草稿，由你在「待确认导入」逐条审核后才入库；提交前可预览实际变更，支持保留/恢复草稿、去重、批量改分类与按批次撤销。
- **需求助手**：输入目标、期望产物和限制，从本地目录给出分步做法、产出与可用工具；支持多目标、逐步校正、修订需求、只重新匹配受影响步骤，并可将步骤另存为工作流程。若需求要求「先确认再交付」，结果会停在「待确认」保留需求理解与拟议工具；支持按步骤检索可复用方法，以及「只推荐 Agent / 不用 Skill」等边界。
- **客户端交接**：按工具、备选和执行顺序核对条目版本与依赖后，复制调用指令交给 Codex 或 Copilot；交接窗口可先「预览提示词…」，确认后再复制；客户端会先核对版本、流程依赖和缺失资料，再等你确认。
- **AI 辅助**：兼容 OpenAI Chat Completions 接口，可补全中文用途/分类、整理套装、补全项目启动方案，并支持思考强度（服务默认 / 低 / 中 / 高）；不配置 AI 也可完整使用本地目录功能。
- **本地 MCP 服务**：通过 stdio 提供 `catalog_search`、`catalog_get`、`catalog_check_plan` 与 `catalog_install`；预检只读，安装不覆盖已有文件、不执行内容。
- **便携备份与恢复**：`设置 → 导出备份…` 将目录与 Skill 归档打包为便携 ZIP，可在目标位置预览后恢复；备份不包含 API Key、本机设置、导入历史或项目源码。
- **隐私优先**：纯本地运行、无遥测；API Key 使用 Windows DPAPI 加密，`data/` 目录不进入版本库。

## 快速开始

### 下载发布版

前往 [Releases](../../releases) 页面下载 `AI兵器谱.exe`。这是单文件启动器，内含 Python 与 Tk 运行时，无需另装 Python 或 Node。将其与 `data/` 目录放在同一级运行（`data/` 首次保存时自动创建）。

> 仅支持 Windows 10/11 x64，已适配高 DPI 显示。首次打开为空目录；迁移时先关闭程序，再移动整个项目目录，或使用内置的导出/恢复备份。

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

1. **导入**：「导入目录…」选择 Skills / 安装套装 / Agent 角色 / 自部署项目，或「文件或文字识别…」添加单个文件或文本；审核页可「预览变更」「保留草稿」，提交后才会写入。
2. **配置 AI（可选）**：在「设置 → AI 设置」填入兼容 OpenAI Chat Completions 的 API 地址与模型名，按需选择思考强度，测试连接后保存。
3. **审核入库**：在「待确认导入」核对名称、描述、中文用途和推荐分类，点击「导入所选」才会写入目录与历史。
4. **需求助手**：左侧切到「需求助手」，描述目标、期望产物与限制（可附加一份不超过 12,000 字的文本资料），点「获取推荐」。可逐条校正、修订需求，核对后「交给客户端…」复制调用指令。
5. **备份与迁移**：`设置 → 导出备份…` / `恢复备份…`；跨电脑时重新填写 API Key，并更新 MCP 的启动路径。

完整的导入细则、需求助手、交接核对、搜索对比、分类管理、工作流程与 MCP 接入说明，请看 **[docs/使用手册.md](docs/使用手册.md)**。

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

- 所有数据保存在本机 `data/` 目录：`catalog.json`（目录）、`desktop-settings.json`（AI 配置，Key 经 DPAPI 加密）、`import-history.json`（导入历史）与 `skills/`（Skill 归档文件）。**`data/` 已在 `.gitignore` 中忽略，不会进入仓库。**
- 「导出备份…」生成的便携 ZIP 只包含目录与 Skill 归档，不包含 API Key、本机设置、导入历史或项目源码；跨电脑后需重新配置 AI 并更新 MCP 启动路径。
- 程序不含遥测或云同步；只有你主动点击 AI 分析或获取推荐时，才会把所选需求与资料发送到你配置的 AI 服务。
- 向非本机 HTTP 地址发送 Key 需手动勾选授权；MCP 安装需显式指定 `--workspace`，默认只读。
- 安全模型与漏洞上报方式见 [SECURITY.md](SECURITY.md)。

## 项目结构

```text
.
├── Desktop.pyw              # 桌面版入口
├── Launch.cmd               # 源码启动脚本
├── desktop_ui.py            # Tkinter 主界面
├── desktop_core.py          # 目录、导入、AI、归档与条目版本
├── desktop_search.py        # 本地搜索与任务推荐
├── desktop_compare.py       # 条目并排对比
├── desktop_recommend.py     # 需求助手：目录匹配与步骤方案
├── desktop_recommend_ui.py  # 需求助手界面、校正与交接
├── desktop_backup.py        # 便携备份导出、预览与恢复
├── desktop_display.py       # Windows 高 DPI 适配
├── catalog_mcp.py           # 本地 stdio MCP 服务
├── desktop_assets/          # 图标资源（含 Lucide 许可）
├── build/                   # EXE 打包、图标生成与校验脚本
├── docs/                    # 使用手册
├── tests/                   # 单元测试
├── data/                    # 本地数据（不入库，自动创建）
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

本项目基于 [MIT License](LICENSE) 开源，版权归 © 2026 Num58 所有。界面图标基于 Lucide 图标集，许可见 [desktop_assets/lucide.LICENSE](desktop_assets/lucide.LICENSE)。
