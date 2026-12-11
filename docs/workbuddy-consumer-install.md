# Trimate 普通用户交付

## 唯一交付文件

给朋友发送 [GitHub 发布页](https://github.com/haoqizhu1998/Trimate-Engine/releases)已发布的 ZIP；当前源码本地构建文件为 `dist/consumer/Trimate-V1.20.0.zip`。版本号来自 `packaging/release-version.txt`；构建脚本验证新包完整性后，只保留当前版本的 Trimate ZIP。

朋友把 ZIP 作为附件发送到支持本机文件与命令的 DeepSeek Harness、WorkBuddy 或 GPT/Codex 本地对话，再说“开始使用 Trimate”。`00-请AI先读.md` 是 AI 入口；`product/` 包含常驻 Agent、17 个场景 Skill 和能力清单。AI 先运行本机自动安装入口：复用或建立默认空档案，配置 MCP；Harness / WorkBuddy 还会获得专用工作区、常驻指令和原生 Skill，随后核验工具是否真的加载。压缩包没有个人数据或设备凭据，不能仅凭附件声称已连接佳明、高驰或开启自动同步。

ZIP 内保留 `install/macOS/` 和 `install/Windows/` 本机引擎安装文件及 `bootstrap-local.py`。原生 Skill 由同一份产品方法生成，不另维护 WorkBuddy 专属方法。首次安装后在目标宿主打开打印出的工作区并信任项目，新建对话加载入口。重复安装保留其他连接器；冲突或受管文件被手动修改时停止覆盖。用户仍需审核系统操作，完成设备登录、连接器信任和必要授权。普通 GPT 网页对话上传 ZIP 不会安装本机 MCP 或持续同步。

WorkBuddy [任务对话文档](https://www.workbuddy.cn/docs/workbuddy/Conversation)确认对话支持 ZIP 附件；[权限文档](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)说明执行脚本和敏感操作可能需要用户确认。OpenAI [使用文档](https://learn.chatgpt.com/docs/use-chatgpt)说明附件和本地 Work 的能力边界；[MCP 文档](https://learn.chatgpt.com/docs/extend/mcp)说明网页端通过插件使用远程 MCP，不读取本机配置。普通 GPT 对话是否能读取此 ZIP，仍须在朋友的目标账号上实测。

## 构建与验证

```bash
uv build --wheel --out-dir dist/wheels
.venv/bin/python scripts/build_consumer_release.py \
  --wheel dist/wheels/athlete_growth-0.21.0-py3-none-any.whl
```

构建器只读取产品 wheel、Agent/Skill 定义与公开安装文件，不读取用户私有目录。内部引擎版本由 `pyproject.toml` 管理，当前是 `0.21.0`；对外 ZIP 的版本是 `1.20.0`。自动入口的配置保护和 ZIP 内容已通过本地测试；Mac/Windows 朋友实机和 WorkBuddy 客户端端到端安装仍待验证。

可在 macOS 用临时用户目录运行发布包验收：

```bash
.venv/bin/python scripts/smoke_host_install.py dist/consumer/Trimate-V1.20.0.zip
```

该检查使用隔离的应用、数据和宿主配置目录，不修改 `HOME`。它解压 ZIP、实际安装及再次安装引擎，验证两个宿主的配置保留和打包后 MCP 的握手；需要联网下载公开依赖。它不能替代 Windows、真实客户端和设备账号验收。工作区与命令见 [宿主安装](../experience/docs/host-installation.md)。

连接本机后可调用 `get_runtime_status` 检查实际引擎/Agent/能力契约及工具清单；也可运行 `athlete-growth runtime-status`。2026-12-11 主工作区整合开发包（`dist/development/Trimate-V1.20.0.zip`）预期为引擎 0.21.0、Agent 1.20.0、能力契约 1.27、71 个工具，包含只读方法检索；此前独立有氧跑分支包为 70 个工具。公开 V1.19.0 包仍为引擎 0.20.0、Agent 1.19.0、能力契约 1.26、70 个工具。工具存在不能替代宿主常驻指令和真实设备授权验收。

本分支新增有氧持续跑方法属于 V1.20.0 开发版，公开 GitHub Release/INSTALL 入口仍固定 V1.19.0，需经新的发布流程后更新。
