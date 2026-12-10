# 松拓、华米、华为、苹果数据连接现状

Trimate 现在提供第三条路径：**用户授权本机桥接后，AI 主动查询指定日期，查询结果校验、去重并写入用户自己的私有库**。对话宿主调用 `query_device_source`；本机也可运行 `device-query`。这个动作不要求用户每次导出文件。首次连接仍需本人在设备或桥接程序中授权。主动查询与后台持续同步是不同能力；四条新路径尚未以真实账号或设备验收。

| 来源 | 主动查询入库 | 数据范围与限制 | 后台持续同步 |
| --- | --- | --- | --- |
| 松拓 Suunto | 本人用 [suuntool](https://github.com/tajchert/suuntool) 本机登录后，读取训练列表，并尝试逐项 FIT 细节 | 目前只覆盖训练；FIT 不可用时仅保留汇总并标缺口。个人接口为非官方路径 | 未接入后台任务 |
| 华米 / Amazfit / Zepp | 本人授权 [ZeppBridge](https://github.com/lingcang728/ZeppBridge) 后，主动同步并读取完整 JSON | 活动、睡眠、心率、HRV 样本、步数、体重；细节取决于桥接返回 | 可选后台轮询，需单独安装任务 |
| 华为运动健康 | 本人授权本机 [huaweihealth-mcp](https://github.com/alexeykomissarov/huaweihealth-mcp) 后，查询训练、睡眠、心率、HRV、步数和体重 | 训练仅有汇总，没有逐段/轨迹；其 `cn` 区域支持尚待中国区账号实测；该桥接使用非官方接口 | 未接入后台任务 |
| 苹果健康 / Apple Watch | iPhone HealthKit 采集端写入用户 Mac 上 [health-hub](https://github.com/bubiji/health-hub) 的本地库，Trimate 主动读取 | 训练概要、睡眠、体重、静息心率、HRV SDNN 样本、逐点心率、步数区间样本；无训练圈段/路线；目前只支持 iPhone + Mac | 手机到 Mac 由桥接负责；Trimate 仍需主动查询 |

官方依据：[Suunto API 准入与个人使用限制](https://apizone.suunto.com/faq)、[Suunto App 导出格式](https://us.suunto.com/pages/what-type-of-files-can-i-export-from-the-suunto-app)、[Zepp 平台与数据交付](https://devopen.zepp.com/docs/getting-started/introduction)、[Zepp 接入前提](https://devopen.zepp.com/docs/getting-started/quick-start)、[华为 Health Kit 申请](https://developer.huawei.com/consumer/en/doc/hmscore-guides-v5/apply-kitservice-0000001050071707-V5/)、[Apple HealthKit 后台交付](https://developer.apple.com/documentation/healthkit/reading-data-from-healthkit)。

## 主动查询并写入私有库

用户只需对 AI 说“查询我 11 月 28 日的松拓数据并同步”，Trimate 调用 `query_device_source`；或者在用户自己的电脑运行：

```sh
athlete-growth device-query --source suunto --start 2026-11-28 --end 2026-11-28
athlete-growth device-query --source zepp --start 2026-11-28 --end 2026-11-28
athlete-growth device-query --source huawei-health --start 2026-11-28 --end 2026-11-28
athlete-growth device-query --source apple-health --start 2026-11-28 --end 2026-11-28
```

每次最多查询连续 31 天。返回 `completed` 及新增、修正、重复数量，才表示查询结果已入库；`unavailable_or_invalid` 表示本机桥接未准备好或返回数据不符合契约，本轮没有写入。相同来源稳定 ID 的重复记录不会复制。不同来源若记录的是同一活动，现有跨来源重复检测会提示核查；不要把不同设备的数据直接相加。

首次连接：松拓在本机安装 suuntool 并完成 `suuntool login`；华米安装 ZeppBridge 并在桌面端授权；华为以 `HUAWEI_REGION=cn` 配置 huaweihealth-mcp，登录后将其 HTTP MCP **仅绑定本机回环地址**，默认查询 `http://127.0.0.1:8000/mcp`（可设置 `ATHLETE_GROWTH_HUAWEI_MCP_URL` 为其他回环地址）；苹果在 iPhone 上安装并授权 health-hub 采集端，在 Mac 接收端创建 `health.sqlite`，随后本机一次性运行 `athlete-growth apple-health-hub-connect /path/to/health.sqlite`。这些都是用户自己的授权步骤，账号、验证码和 Token 不进入聊天或产品仓。苹果路径当前没有 Windows 桥接。

对话宿主必须连接 Trimate 的本机 MCP 才能调用主动查询工具。只将 ZIP 附给不具备本机工具执行权限的网页聊天，无法读取用户电脑上的桥接或数据库。

## 本机导入

```sh
athlete-growth import-file /path/to/suunto-activity.fit --source suunto
athlete-growth import-file /path/to/apple_health_export.zip --source apple-health
athlete-growth import-file /path/to/export.xml --source apple-health
athlete-growth import-file /path/to/standard-export.fit --source zepp
athlete-growth import-file /path/to/standard-export.tcx --source huawei-health
```

苹果 ZIP 需包含唯一的 `export.xml`。苹果训练仅导入 XML 中的训练概要；该导出中的 GPS 路线、逐秒采样、训练圈段尚未接入，不应给出基于这些细节的分析。睡眠记录合并重叠的“已睡”区间，以睡眠结束日期归档；多设备重复睡眠可能需要用户核查。苹果 HRV SDNN 单样本保留为 `hrv-sample`，不会伪装成 Garmin 式“整夜平均 HRV”。

CSV/JSON 需要符合 Trimate `import-file` 字段格式，厂商原生压缩包不能直接改后缀导入。`import-file` 不会安装后台任务，不会持续读取手机，也不会连接厂商账号。每个用户必须在自己设备上授权、导出或配置；Trimate 不收集他人的账号密码或共享密钥。

## ZeppBridge 试验性持续同步

Trimate 的 `zepp` 适配器调用用户本机的 [ZeppBridge](https://github.com/lingcang728/ZeppBridge) CLI：每次后台任务先执行 `sync --mode incremental --json`，成功后执行日期范围内的 JSON `full` 导出，核对 `zeppbridge.records.v2` 契约，再按稳定运动 ID / 日期指标写入私有库。重复轮询不会重复计算同一训练，新增记录会进入已有分析与通知循环。心率和 HRV 逐点记录按天保留为序列；HRV 样本不会被冒充成整夜平均值。活动保留设备圈段、逐点样本与导出的按公里分段；尚未拉到细节的活动标记为部分数据。

先在 ZeppBridge 桌面端由用户本人完成授权并至少同步一次。ZeppBridge CLI 通常随桌面应用安装；Trimate 会尝试系统 PATH 及常见安装路径，也可设置 `ATHLETE_GROWTH_ZEPPBRIDGE_CLI` 为 CLI 绝对路径。然后在本机运行：

```sh
athlete-growth sync --source zepp --start 2026-11-01 --end 2026-11-30
athlete-growth automation-configure --source zepp --interval-minutes 120
athlete-growth automation-run-once --force
athlete-growth automation-status
```

只有系统后台任务已经安装并运行时，才会按策略持续轮询；Mac 用 `automation-install-macos`，Windows 用 `automation-install-windows`。CLI 不可用、账号失效、同步不完整或导出契约变更时，本轮失败并在自动同步状态中保留错误，不会把旧文件误报为新数据。当前仓库没有 ZeppBridge 可执行文件和真实账号，以上链路仅通过合成数据验证。ZeppBridge 的官方授权可能经过其运营的中转服务，用户应先查看其授权说明。

## 自动同步的下一阶段

1. 苹果：验收 health-hub 的手机采集、Mac 本地交付、离线重试和隐私边界；随后才考虑在 Trimate 中安装后台主动查询任务。
2. 华米：先用用户账号验收 ZeppBridge 本机 CLI 链路；若以后获得 Zepp 合作伙伴资质，再接官方 OAuth、活动 FIT 与健康指标交付。
3. 松拓：优先争取官方合作伙伴 API，验证活动 FIT 与身体数据覆盖，再考虑后台轮询。
4. 华为：先用中国区真实账号验证本机 MCP 的登录、数据范围和稳定性；正式产品研究官方 Health Kit 接入。

开源 MCP 提供了一条可供用户自行选择的实验路径，但必须把“AI 在线查询到一条数据”和“该数据已规范化、去重并持久同步到 Trimate 私有库”分开。即便 MCP 已连接，Trimate 仍需有独立的导入适配器、增量游标、失败重试和质量校验，才能开启产品自动同步。

松拓、华为与苹果的主动查询入口已经接入，但没有真实授权、设备和测试账号时不能声明“用户数据已经同步”或“自动持续同步已经启用”。

## 开源方案取舍

截至 2026-11-30，已找到以下开源项目。**四种主动查询适配器已接入 Trimate；只有 ZeppBridge CLI 另接入后台循环；全部仍未用真实账号验收**：

| 来源 | 可研究的项目 | 能力与限制 | 产品判断 |
| --- | --- | --- | --- |
| 松拓 | [suuntool](https://github.com/tajchert/suuntool)；[jb381/suunto-mcp](https://github.com/jb381/suunto-mcp) | 前者可用个人账号本机登录，读取训练与睡眠等，但用非公开接口，仓库标注可能违反服务条款；后者走官方 Cloud API，仍需合作伙伴凭据 | 已接前者的训练查询与 FIT 细节试验路径；正式发布优先官方接口 |
| 华米 / Zepp | [ZeppBridge](https://github.com/lingcang728/ZeppBridge)；[frankherchet/zepp-mcp](https://github.com/frankherchet/zepp-mcp) | ZeppBridge 有桌面端、CLI、只读 MCP 和本地库；官方授权经其运营的中转服务，额外数据走应用接口。后者自托管，但使用逆向接口，当前仅列出训练列表/详情工具 | 已接 CLI 试验性轮询；需真实账号和不同指标覆盖验收 |
| 华为 | [huaweihealth-mcp](https://github.com/alexeykomissarov/huaweihealth-mcp)；[Huawei Training Camp MCP](https://github.com/yinxu-xiong/huawei-training-camp-mcp-connector) | 前者可读身体、睡眠和训练汇总，支持 `cn` 区域，但逆向应用接口，训练仅汇总且查询窗口有限；后者读取网页版 Training Camp，会话获取在 Windows/Edge 上较完整 | 已接前者本机 MCP 主动查询入库；仍需中国区真实账号验收，训练细节依然缺失 |
| 苹果健康 | [health-hub](https://github.com/bubiji/health-hub)；[apple-health-mcp](https://github.com/davidmosiah/apple-health-mcp) | 前者有 iPhone HealthKit 采集端、Mac 本地库与 MCP，可持续传输，但需要安装/签名 iOS 应用且目前仅面向 iPhone+Mac；后者只读取手动导出文件 | 已接前者本地 SQLite 的主动查询入库；跨平台仍保留 XML/ZIP 导入 |

这些 MCP 的仓库许可与产品准入是两件事。正式复用前还须检查其许可证、账号授权流程、是否把数据或 token 交给第三方、历史补齐与逐条详情覆盖、跨平台安装和失败重试。不能把第三方 MCP 的查询结果直接当作 Trimate 的已同步数据。

## 区分运行版本、主动查询与后台同步

`athlete-growth runtime-status` 或 `get_runtime_status` 读取实际服务的引擎、Agent 和能力契约版本，以及当前工具清单。它不能判断当前宿主是否加载了同版常驻指令。

`athlete-growth device-status` 或 `get_device_connection_status` 分别显示每个新来源的最后查询结果、最后成功时间和后台策略；此操作不联网验证账号。查询失败保留历史成功时间，但状态仍显示最近失败。按需查询成功后可读取日报/活动分析，它不自动开启后台任务，也不自动生成后台分析快照或通知。

显式日期查询不继承或推进后台同步游标，历史补查不会改变后台下一次增量范围。
