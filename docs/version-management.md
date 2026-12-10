# Git 与版本管理

Trimate 已使用 Git 和 GitHub 管理产品。普通用户通过仓库链接安装已发布版本，不需要 Git。Git 管理源码、Agent/Skill、数据库结构、合成测试和文档；私有数据库、凭据、训练记录及模型密钥由 `.gitignore` 排除，并且不能提交到 Git 历史或 Release。

## 开发与合并

1. 从最新 `main` 建立 `codex/<功能名>` 分支，按具体能力提交。
2. PR 描述问题、最终行为、验证结果和已知限制；CI 检查测试、lint、类型与产品契约。
3. CI 通过后合并至 `main`。不要将普通用户指向未发布分支，也不要提交构建产物或私有数据。
4. 发布前核对 `git status`、提交差异和敏感内容。`main` 的协作规范目前由 PR 流程执行，未声称已启用服务端分支保护。

## 版本字段

| 字段 | 位置 | 用途 |
|---|---|---|
| 对外产品版本 | `packaging/release-version.txt` | ZIP、Git 标签、Release，例如 V1.19.0 |
| 引擎版本 | `pyproject.toml`、`src/athlete_growth/__init__.py` | 安装与运行探针，例如 0.20.0 |
| Agent 与 Skill | `experience/manifest.json` | 方法及入口版本，可独立演进 |
| 能力契约 | 同一 manifest | 工具语义兼容性，例如 1.26 |

发布使用语义化版本：补丁修复递增 patch，向后兼容能力递增 minor，不兼容改动递增 major。多组版本承担不同职责，不要求数值相同。修改后运行 `scripts/check_product_contract.py`。同时更新 `INSTALL.md`、下载器默认版本、README 与对应发布说明。

## 标签与发布

1. 在通过检查且已合并的源码提交上创建注释标签 `V<产品版本>`，推送标签；已有标签不移动、不重写。
2. 在 GitHub Actions 手动运行 `Release` 工作流，输入现有标签。它从该标签重新测试、构建 ZIP，记录 `release.json.source_commit`，生成 `SHA256SUMS.txt`。
3. macOS 隔离安装和 Windows 脚本语法检查通过后，工作流创建草稿、上传已校验资产并发布为 Latest。重复发布同名版本会失败，避免静默替换已发安装包。
4. 发布后匿名下载 ZIP 和校验文件，核对 SHA-256、包内版本、源码提交，以及 `INSTALL.md` 中固定标签的下载器链接。

CI 的 Windows 语法检查不代表 Windows 完整安装通过；macOS 独立 MCP 握手也不代表宿主模型读取入口成功。真实客户端、全新机器和设备账号分别记录验收结果。

## 回退

发现损坏资产、错误配置写入或私有数据泄露时，由维护者停止推荐该版本，保留现场并按 `SECURITY.md` 处理。修复后发布新的 patch 版本；不移动原标签或原地覆盖安装包。

用户可运行 `host-unconfigure --host <宿主>` 移除此产品的连接，保留工作区和私有数据；指令、配置的手动修改会阻止自动覆盖。需要退回旧引擎时先备份私有库，核对格式兼容性并使用旧版独立工作区；不承诺任意旧版本能读取新版数据库。
