# ChatNet

ChatNet 是 ChatArch 的通用网络工具包，提供 Wi-Fi 连接和 TP-Link 路由器管理、网络诊断、链接检查、显式代理和可复用的门户会话接口。

[文档站](https://arch.gh.wzhecnu.cn/ChatNet/) · [英文版](README.en.md) · [快速开始](docs/quickstart.md) · [CLI 树](docs/cli-tree.md)

## 按任务选择

| 需要完成的事 | 入口 | 边界 |
| --- | --- | --- |
| 查看无线能力、扫描、连接已有网络 | [Wi-Fi 管理](docs/wifi-management.md) | macOS CoreWLAN 或 Linux NetworkManager；凭据由系统或受控输入提供 |
| 查询 WAN IPv4、查看或更新端口映射 | [TP-Link 路由器](docs/tplogin.md) | 需要兼容的路由器管理接口和管理密码。更新前可用 `--dry-run` 预览 |
| 查看工具、平台和权限要求 | [能力与接口](docs/capabilities.md) | 安装 Python 包不等于具备无线硬件或系统授权 |
| 观察授权网络、验证已有离线材料 | [观测与离线验证](docs/wifi.md) | 独立的可选功能，不是普通连接的前置步骤 |
| 诊断并受控恢复 Linux 网络 | [离线网络恢复](docs/recovery.md) | 显式单次恢复，受身份、管理路径和预算约束 |
| 检查链接、端口与服务，使用代理 | [快速开始](docs/quickstart.md) | 保留通用网络工具；应用专用门户业务由上层包承担 |

## 安装与查看

```sh
python -m pip install ChatNet
chatnet --help
chatnet --tree
chatnet --tree-brief
chatnet wifi capabilities
chatnet wifi interfaces
```

`chatnet --tree` 包含参数签名，`chatnet --tree-brief` 保留相同节点和说明；二者均由 ChatStyle 从真实注册表生成。能力检查不下载组件、不修改网络。没有受支持后端时，查看返回的 `available` 和限制说明。

普通 Wi-Fi 管理不需要 Hashcat 或监控模式网卡。macOS 使用系统 CoreWLAN，首次构建辅助程序需要 Swift 工具链；Linux 需要已运行的 NetworkManager 和 `nmcli`。定位授权、系统策略及网卡/驱动能力可能限制结果。ChatNet 不安装驱动、替换网络栈或启用新的后台服务。

## 连接与凭据

先通过 `wifi profiles` 选择已有配置，再用 `wifi connect --profile` 复用系统凭据。新网络口令只通过隐藏交互或 `--password-stdin` 输入，不提供明文密码命令行参数。连接和断开会影响选定无线接口，状态回读不代表 Internet 已可用。Linux 新配置仅存于当前系统会话，不自动连接、不保存口令。

ChatNet 自有运行态位于 `$CHATARCH_HOME`，未设置时使用 `~/.chatarch`；系统已有配置和钥匙串仍由操作系统维护。代理配置继续由 ChatEnv 的 `ChatNet` 配置类型管理。密码和令牌不进入普通 JSON 或文档。

## 从 ChatTool 迁移 TP-Link 管理

从 0.2.7 起，将 `chattool tplogin` 换成 `chatnet tplogin`，Python 使用 `from chatnet import TPLogin`。已有 ChatEnv `TPLink` 配置和规则备份可以继续使用。首次使用请先[配置管理地址和密码](docs/tplogin.md)。

```sh
chatnet tplogin wan -I
chatnet tplogin ufw status
```

## 开发与接口

```sh
python -m pip install -e ".[dev,docs]"
python -m pytest -q
mkdocs build --strict
```

[Python 接口](docs/api.md) 可直接复用管理与诊断函数，无需从 Python 再启动 CLI。应用层校园门户逻辑属于 `ChatECNU` 等上层包，ChatNet 保持应用无关。
