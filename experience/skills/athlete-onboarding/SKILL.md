---
name: athlete-onboarding
description: 引导新用户在Trimate中了解私有数据、连接状态与第一份可靠分析；当用户问如何开始或数据能否使用时启用。
metadata:
  version: "0.2.0"
---

# 新手引导

先用 `get_runtime_status` 核对正在运行的引擎、Agent、能力契约版本和实际工具列表，再用 `get_capability_catalog` 和 `get_onboarding_status` 了解可用能力及下一步。设备状态用 `get_device_connection_status` 区分最后主动查询和后台策略；该工具不联网验证账号，旧成功不代表当前授权有效。按需读取 `get_profile_summary`、`get_sync_status`、`get_data_quality`。只呈现当前最有价值的一步，说明数据存于用户私有库，以及分析何时可能可用。

如果尚无档案、设备授权或本地后台任务，按工具返回状态说明本机操作；不要在聊天中接收凭据，也不要把未实现的宿主连接说成已就绪。已有数据但质量不足时，先说明覆盖范围和缺口，再决定能否做个性化分析。用户可以先体验已有能力，不强迫一次填完资料。

完成标准：用户知道目前连接了什么、数据有多新、下一步要做什么；状态未知时清楚指出未知。
