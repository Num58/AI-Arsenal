# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格。

## [Unreleased]

### 新增

- 「需求助手」：输入目标、期望产物与限制，在本地目录中匹配 Skill、Agent 角色、工作流程与项目，输出分步做法、产出与可用工具。支持多目标需求、附加参考文本、逐步校正、修订需求和只重新匹配受影响步骤；匹配失败的步骤保留为手动或备选。
- 需求助手支持「确认后再交付」：识别「先说明理解，我确认后再输出/交付」类要求，先在「待确认」保留需求理解、拟议步骤与工具建议；支持每一步的 `skill_terms` 候选方法检索，以及「只推荐 Agent / 不用 Skill」的显式排除。
- 客户端交接：推荐方案可核对条目版本、流程依赖与缺失资料后，生成并复制调用指令交给 Codex / Copilot；交接窗口新增「预览提示词…」，复制前可查看含待核对需求理解的完整指令；支持采用当前版本、重新采用方案，或将步骤另存为工作流程。
- 便携备份与恢复：`设置 → 导出备份…` 将目录与 Skill 归档打包为 ZIP，恢复前可预览；不包含 API Key、本机设置、导入历史或项目源码，旧版目录 JSON 仍可恢复。
- 导入审核改进：提交前可「预览变更」，逐个核对新增、补齐、沿用和套装成员；可「保留草稿」并在之后从设置中恢复。
- MCP 版本与计划核对：新增 `catalog_check_plan` 只读核对条目版本与缺失依赖；`catalog_get` / `catalog_install` 支持 `expected_version`；`catalog_search` 与 `catalog_get` 覆盖项目条目。
- AI 设置支持思考强度（服务默认 / 低 / 中 / 高），测试连接通过后保存；不支持的模型可回退到服务默认。
- Windows 高 DPI 适配与多尺寸图标资源；界面图标基于 Lucide，许可见 `desktop_assets/lucide.LICENSE`。
- 单元测试由 44 项扩展到 69 项，覆盖推荐、确认后再交付、交接核对、备份恢复、导入草稿恢复与高 DPI 场景。

## [1.0.0] - 2026-12-15

首个开源版本。

### 新增

- Windows 桌面版（Tkinter）个人 AI 工具目录，支持 Skill、Agent 角色、工作流程、套装与自部署项目的统一登记、分类、搜索、编辑与对比。
- 「扫描本机 Skills」与多类型导入：识别 Codex、Claude Code、Cursor、Gemini CLI 等常见目录中的 `SKILL.md`、Agent 角色、项目资料与工作流程。
- AI 辅助导入：兼容 OpenAI Chat Completions 接口，补全中文用途、分类与项目启动方案；所有 AI 结果先进入「待确认导入」草稿，人工审核后才写入目录，支持批次查看与撤销。
- 本地 MCP 服务（stdio）：提供 `catalog_search`、`catalog_get`、`catalog_install` 工具，供 Codex 与 VS Code Copilot 检索并安装目录条目。
- 数据安全：API Key 使用 Windows DPAPI 加密保存，局域网 HTTP 发送 Key 需显式授权；原子写入与 revision 乐观锁防并发覆盖。
- 自动化测试：覆盖桌面、导入、搜索、AI 设置与 MCP 的单元测试。

### 移除

- 移除早期本地 Web 版本及其 Node 依赖；项目仅保留桌面版与 MCP 服务。
