# Codex 开发、DeepSeek Harness / WorkBuddy 使用的部署方案

V1.21.0 包含引擎 0.22.0、17 个 Skill、71 个 MCP 工具。桌面 AI 连接与独立网页的入口见[安装说明](../INSTALL.md)。安装探针和实际宿主模型验收分开记录。

## 产品与开发分离

Codex 维护统一产品定义，用户在 DeepSeek Harness 或 WorkBuddy 内运行发布版。日常使用不依赖开发者的 Codex 进程、聊天历史或源码目录。宿主模型执行 Agent 指令和 Skill 方法；本机引擎负责领域规则、计算、校验、入库和保存。

```mermaid
flowchart TB
    Dev[Codex 开发与验证] --> Source[统一 Agent / Skill / 引擎 / 工具契约]
    Source --> Release[版本化发布包]
    Release --> DSH[DeepSeek Harness 专用工作区]
    Release --> WB[WorkBuddy 专用工作区]
    User[用户] --> DSH
    User --> WB
    DSH --> Agent[宿主模型运行常驻 Trimate Agent]
    WB --> Agent
    Agent --> Skills[按需使用产品 Skill]
    Agent --> MCP[本机 Trimate MCP]
    Skills --> MCP
    MCP --> Engine[产品引擎与业务用例]
    Engine <--> Vault[(该用户私有库)]
    Engine --> Devices[本人授权的设备连接]
    Worker[独立本机后台任务] --> Engine
```

用户只需选择一个宿主。同一人在两个宿主使用同一私有库时，业务状态相同，但聊天上下文不会自动互通，也无需重复安装后台任务。

## 已实现的宿主适配

| 部分 | 当前实现 | 仍需验收 |
|---|---|---|
| 通用产品 | 同一 wheel 生成独立工作区、常驻指令、17 个原生 Skill、参考资料和工具目录 | 跨模型路由与确认行为 |
| DeepSeek Harness | 项目 `AGENTS.md`、`.dsh/skills/`，默认 `desktop` Profile 的独立 stdio MCP 条目 | 客户端重载、新对话与重启后指令加载、模型实际调用 |
| WorkBuddy | 项目 `CODEBUDDY.md`、`.codebuddy/agents/trimate.md`、`.workbuddy/skills/`，本机 MCP 配置 | 项目信任后指令加载、新对话与重启后常驻、模型实际调用 |
| 更新与验证 | `host-configure`、`host-check`、`host-unconfigure`；备份、内容校验、重复安装、升级及写入失败回滚 | Windows 实机及全新机器 |
| 数据与同步 | 复用个人档案、私有库和既有连接策略 | 每位用户本人设备授权和各来源覆盖 |

WorkBuddy 使用官方[项目文件约定](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Project)，不假定已注册全局市场专家。[专家定义](https://open.workbuddy.cn/docs/expert)是项目入口的补充。Harness 使用官方[项目指令](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/context/agent-instructions/README.md)、[Skill 发现](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/skill/skill-filesystem/README.md)和 [stdio MCP 客户端](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.md)。`desktop` Profile 由桌面客户端管理，安装器只增补自有 MCP 补丁，不用 CLI 重建它。

当前本机检测到 DeepSeek Harness 0.2.2-rc.3、WorkBuddy 5.11.3。已从本机 WorkBuddy 发布资源核对到项目技能发现目录为 `.workbuddy/skills`，同时输出 `.codebuddy/skills` 兼容副本。项目入口 `CODEBUDDY.md` 与 `AGENTS.md` 也已在加载代码中核对。检测到应用不等于模型行为验收通过；Harness 仍在快速迭代，升级宿主后应复测。

## 安装与完成标准

1. 解压唯一 ZIP，由 AI 运行系统安装器的 `--automated deepseek-harness` 或 `--automated workbuddy`；用户也可双击选择宿主。详细命令见包内 `宿主连接.md`。
2. 在宿主打开安装器打印的工作区，信任项目并新建对话，按客户端提示重载连接。
3. `host-check` 校验文件、配置及独立 MCP 进程的版本和工具清单，不将 `tool_verified_in_host` 或 `instruction_load_verified_in_host` 标记为真。
4. 在客户端验证新手引导、完整训练分析、目标与计划、预览后确认、双练/砖课及一次本人授权的设备查询。
5. 新建对话、重启宿主后复测，确认不依赖 Codex 开着；Windows 另做实机验收。

常驻以 Trimate 专用项目为作用域，不介入无关聊天。安装保留用户数据和其他连接器；同名连接指向其他库或用户改过受管文件时停止覆盖。卸载连接保留私有库和工作区。安装探针通过不能代替真实宿主对话、设备授权或后台同步验收。
