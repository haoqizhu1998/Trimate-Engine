# 把这个链接交给 AI，开始使用 Trimate

用户只需把仓库链接发给 **DeepSeek Harness（DPH）或 WorkBuddy（WB）桌面端**，并发送：

> 请从 https://github.com/haoqizhu1998/Trimate-Engine 安装 Trimate，并引导我开始使用。

当前安装版本：**V1.19.0**。首次安装需要联网。用户的数据保存在自己的电脑上；设备登录、项目信任和客户端必要授权由用户本人完成。安装后在 Trimate 专用工作区中开始新的对话。

## 给执行安装的 AI

这是用户安装流程。请先识别当前实际宿主、操作系统和本机执行权限。不要把模型名称当作宿主名称，也不要进入产品源码开发流程。优先下载已发布的版本包，无需 Git、GitHub 登录或克隆仓库。

1. 确认宿主是 DeepSeek Harness 或 WorkBuddy 桌面端，且能访问网络、下载文件和执行本机命令。不能执行时明确说明边界；不要声称已经安装。
2. 从本仓库 **V1.19.0 标签**获取下方系统下载入口，先读取脚本，再执行。脚本只下载该仓库同版 Release 的 ZIP 和 `SHA256SUMS.txt`，校验 SHA-256 和包内版本后调用原有安装器；下载或校验失败会停止。
3. 安装器建立或复用用户私有档案，安装独立引擎，配置本宿主的常驻 Agent、17 个原生 Skill 和 MCP。不要把整个产品注册成一个偶尔触发的 Skill。
4. 向用户展示安装结果的 `workspace`，引导其在目标宿主打开此目录、信任项目并新建对话；按客户端要求重载 MCP。不要让用户自己编辑配置。
5. 在新对话实际调用 `get_runtime_status` 和 `get_onboarding_status`。预期引擎 **0.20.0**、Agent **1.19.0**、能力契约 **1.26**、工具 **70** 个。独立进程探针通过不能代替宿主实际工具调用。
6. 成功后开始一问一答的新手引导，了解用户的运动或赛事目标，再按需引导本人授权设备。安装包不含设备凭据，安装成功不等于已连接设备或开启后台同步。

### macOS

由 AI 在本机临时目录下载并检查：

```sh
curl --fail --location --proto '=https' --proto-redir '=https' \
  https://raw.githubusercontent.com/haoqizhu1998/Trimate-Engine/V1.19.0/packaging/github/install-macos.sh \
  -o install-trimate.sh
bash install-trimate.sh --host deepseek-harness --version 1.19.0
```

WorkBuddy 使用 `--host workbuddy`。下载器不要求预装 Python；原有系统安装器负责准备运行环境。

### Windows

由 AI 在本机临时目录下载并检查：

```powershell
Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/haoqizhu1998/Trimate-Engine/V1.19.0/packaging/github/install-windows.ps1' -OutFile 'install-trimate.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install-trimate.ps1 -HostName deepseek-harness -Version 1.19.0
```

WorkBuddy 使用 `-HostName workbuddy`。下载器不要求用户预装 Python、Git 或 GitHub CLI。

## 更新与故障处理

- 更新时复用原私有数据仓，保留其他连接器及个人笔记；同名连接冲突、数据仓不同或受管文件被手动修改时停止覆盖。
- 下载器支持 macOS `--download-only`、Windows `-DownloadOnly`，只下载和校验，方便先检查文件。
- GitHub 无法访问时，说明网络错误，可由用户提供同版 ZIP；不自动改用来源不明的镜像。
- 已安装但当前对话看不到工具时，引导打开正确工作区并重载、新建对话；不要反复创建新档案或索取密钥。
- 仅有网页聊天能力的 DeepSeek/GPT 对话不能安装本机 MCP。

本版本已覆盖自动化安装与独立 MCP 校验；真实宿主模型行为、Windows 完整安装及每位用户设备账号仍需分别实测。完整说明见 [宿主安装与验证](experience/docs/host-installation.md)。
