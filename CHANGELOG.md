# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格。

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
