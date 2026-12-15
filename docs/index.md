# ChatNet

管理 Wi-Fi、诊断连接、检查链接和服务，或在 Python 中复用网络接口。ChatNet 统一操作入口，实际无线连接由操作系统执行。

<div class="grid cards" markdown>

- **连接与管理 Wi-Fi**

    查看能力、接口、扫描和已保存配置，使用已知凭据连接。

    [开始管理](wifi-management.md)

- **先确认环境条件**

    区分 Python 依赖、系统后端、权限、硬件与可选计算工具。

    [能力与接口](capabilities.md)

- **选择一个操作**

    从查看状态、连接配置、检查链接或诊断恢复中选择入口。

    [快速开始](quickstart.md)

- **观测与离线验证**

    在有界授权范围内接收流量，或验证已有 hc22000 材料。

    [独立操作指南](wifi.md)

</div>

## 文档地图

| 入口 | 内容 |
| --- | --- |
| [TP-Link 路由器](tplogin.md) | 查询 WAN IPv4、预览与更新端口映射、迁移旧版规则 |
| [CLI 树](cli-tree.md) | 真实完整树、简版树、命令分组与副作用 |
| [Python 接口](api.md) | 可复用函数、结果与异常契约 |
| [离线网络恢复](recovery.md) | Linux 受控单次恢复、预算和私有事件 |

```sh
chatnet --help
chatnet --tree
chatnet --tree-brief
chatnet wifi capabilities
```

普通 Wi-Fi 管理不需要 Hashcat 或监控模式。扫描可能发送探测请求，连接可能切换当前无线网络；已关联不等于 Internet 可达。缺少硬件、系统后端或权限时应查看能力结果，不将其解释为口令错误。
