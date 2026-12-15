# 贡献指南

感谢愿意改进 AI兵器谱！提交 Issue 或 Pull Request 前请先阅读以下约定。

## 开发环境

- Windows 10/11 x64
- Python 3.12（需带 Tk；3.10 及以上可运行源码版，推荐 3.12）
- 无第三方 Python 依赖，仅使用标准库 + Tcl/Tk
- 重新打包 EXE 需要 .NET Framework 4.0 自带的 `csc.exe`（`build/windows_release.py` 会自动调用）

## 本地运行与测试

```powershell
# 源码启动桌面版
py -3.12 Desktop.pyw
# 或直接双击 Launch.cmd

# 运行全部单元测试（需要带 Tk 的 Python）
py -3.12 -m unittest discover -s tests -p "test_*.py" -v
```

测试使用本地模拟 AI 服务与临时目录，不会访问真实 AI 服务或改动 `data/`。

## 提交 PR

1. Fork 仓库并从 `main` 创建分支，例如 `fix/import-dedupe`。
2. 保持改动聚焦，避免无关格式化；沿用现有代码风格（标准库风格、4 空格缩进）。
3. 为行为变更补充或更新 `tests/` 中的测试，并确保全部通过。
4. 提交信息简洁说明「做了什么、为什么」，例如 `fix: 防止导入时重复归档同一 Skill`。
5. 在 PR 描述中关联相关 Issue，并说明验证方式。

## 隐私与数据要求（重要）

- **不要提交 `data/` 目录**：目录记录与导入历史属于个人数据，已在 `.gitignore` 中忽略。
- **不要提交任何密钥、令牌或真实内网地址**；测试数据请使用 `example.test`、`127.0.0.1`、`test-model` 等占位值。
- 不要提交 `AI兵器谱.exe` 等构建产物，发布包通过 GitHub Releases 提供。
- 截图或日志若含个人路径、Key、内网地址，请先脱敏。

## 报告问题

使用仓库的 Issue 模板提交 Bug 或功能建议；安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 许可

提交贡献即表示你同意以 [MIT License](LICENSE) 授权你的改动。
