# 为 Trimate 贡献

欢迎修复问题、改进文档与提交功能建议。请先阅读 [README](README.md) 中的当前能力和限制，以及 [架构](docs/architecture.md) 中的数据边界。

## 开发检查

使用 Python 3.12 或更高版本，在项目目录执行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m unittest discover -s tests -q
.venv/bin/ruff check src tests scripts
```

修改本机 Web 时，在项目根目录用 Node.js 22 或更高版本运行以下检查。测试使用合成数据，无需连接设备或配置模型密钥。

```bash
for script in src/athlete_growth/interfaces/web/static/*.js; do
  node --check "$script" || exit 1
done
node --test tests/web/*.test.cjs tests/unit/test_web_milestones.cjs
```

提交前还应运行 `.venv/bin/pyright src` 和 `.venv/bin/python scripts/check_product_contract.py`；两者已加入 CI 阻断检查。不要通过关闭检查来掩盖错误。

## Git 与版本管理

产品源码、Agent/Skill、数据库结构、合成测试和公开文档均由 Git 管理；普通用户的安装和日常使用不需要 Git。开发使用 `codex/<功能名>` 分支，经 PR 和 CI 合并至 `main`。版本发布绑定不可移动的 `V<版本>` 标签；安装包由对应标签构建，个人数据始终在仓库之外。

版本字段、发布工作流与回退步骤见 [版本管理](docs/version-management.md)。

测试和示例必须使用合成或可公开数据。不要提交真实运动记录、位置轨迹、身体数据、数据库、导出包、密码、Cookie、Token、模型密钥或包含这些信息的日志。提交前检查 `git status` 与待提交差异。涉及 Agent/Skill 的改动，请保留 `experience/manifest.json` 与宿主工具契约的一致性；所有 Skill 均在本仓库直接维护，变更时更新对应版本并校验工具契约。

如果发现可能泄露个人数据或可被利用的安全问题，请按 [安全说明](SECURITY.md) 私下报告。
