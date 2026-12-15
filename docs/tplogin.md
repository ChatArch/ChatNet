# TP-Link 路由器

用 `chatnet tplogin` 查询路由器的 WAN 地址和虚拟服务器规则，或更新一条端口映射。操作前确认能访问受管设备的管理页，且固件兼容 TP-Link 的管理接口。`ufw` 是这里的端口映射命令组，操作对象是路由器。

## 从 ChatTool 迁移

| 原入口 | ChatNet 0.2.7 |
| --- | --- |
| `chattool tplogin info` | `chatnet tplogin info` |
| `chattool tplogin ufw …` | `chatnet tplogin ufw …`，原有子命令和参数沿用 |
| `from chattool.tools import TPLogin` | `from chatnet import TPLogin` |

若同一环境也安装了 ChatTool，请同时升级到 ChatTool 7.1.7 或更高版本，避免旧版与 ChatNet 重复注册 TPLink。用 `chatenv status` 确认 TPLink 的提供方为 `chatnet`。

用 `chatnet --version` 和 `chatnet tplogin --help` 确认当前环境包含此命令组。已有 ChatEnv `TPLink` 配置可直接使用，配置别名仍为 `tplink` 和 `tplogin`。首次设置时，在安装了 ChatNet 的 Python 环境中运行以下命令，按提示填写管理地址和管理密码。

```sh
chatenv init -t tplink -i
```

| 字段 | 填写内容 |
| --- | --- |
| `TPLOGIN_URL` | 路由器管理页地址，默认为 `http://192.168.1.1` |
| `TPLOGIN_AUTH_PASSWORD` | 路由器管理员密码，可能与 Wi-Fi 密码不同。通过敏感字段输入，避免写进命令行或脚本 |

可用 `chatenv test -t tplink` 在本地检查地址格式和密码配置状态。要确认登录与设备通信，请运行下方查询。

## 先看设备和 WAN 地址

```sh
chatnet tplogin info
chatnet tplogin wan -I
chatnet tplogin wan --json -I
chatnet tplogin ufw status
```

`info` 用于核对设备。`wan` 默认仅打印 WAN IPv4，适合脚本读取。登录失败、读取失败或没有有效 IPv4 时，命令返回非零退出码。缺少管理密码时可在终端用 `chatnet tplogin wan -i` 隐藏输入，脚本使用 `-I` 禁止提示。

WAN IPv4 是路由器在上级网络中的地址，可能是私网地址。要验证端口映射是否可用，需从预期的上级网络连接该地址和外部端口。

`--json` 仅输出设备返回的以下字段。

| 字段 | 含义 |
| --- | --- |
| `ipaddr`、`netmask`、`gateway` | WAN IPv4、子网掩码和上级网关 |
| `pri_dns`、`snd_dns` | 主、备 DNS |
| `proto`、`link_status`、`phy_status`、`up_time` | 连接方式、链路状态、物理状态和在线时长 |

只运行 `chatnet tplogin ufw` 也会列出规则，旧脚本中的 `ufw list` 仍可使用。先核对表中的 `NAME`、协议、外部端口、目标地址和内部端口。`ID` 是这次列表的行号，规则变化后应重新查询。

## 按名称更新一条映射

`RULE_SPEC` 写作 `外部端口:目标IPv4:内部端口`。外部端口可以是单个端口或范围，例如 `8443:192.0.2.30:443` 或 `8000-8005:192.0.2.30:8000`。示例使用文档专用地址，请换成实际的局域网目标和规则名。

```sh
chatnet tplogin ufw update 8443:192.0.2.30:443 --name redirect_1 --dry-run -I
```

预览会读取当前规则并显示修改前后的规格和协议，跳过写入。省略 `--proto` 时保留当前协议，显式修改可选 `tcp`、`udp` 或 `all`。需要交互补参时用 `-i`。自动化用 `-I` 禁止提示，缺参时即报错。

确认目标和预览结果后，去掉 `--dry-run` 即会应用更改。更新用于远程管理的映射可能中断当前连接。

```sh
chatnet tplogin ufw update 8443:192.0.2.30:443 --name redirect_1 -I
chatnet tplogin ufw status
```

ChatNet 只对指定规则执行一次增量 `set`，保留其他字段和规则，随后回读核对。更新不会删除并重建规则。相同规格和协议会跳过写入。找不到名称或端口冲突时，先检查当前规则。若写入后回读失败，实际状态可能已改变，请重新查询再决定是否重试。

## 添加、删除和备份

以下是独立操作。添加时 `--proto` 默认为 `all`，建议明确指定服务所需协议。删除时按名称或当前列表的行号二选一。

| 操作 | 命令 |
| --- | --- |
| 添加一条 TCP 映射 | `chatnet tplogin ufw add 8443:192.0.2.30:443 --proto tcp` |
| 按名称删除 | `chatnet tplogin ufw delete --name redirect_1` |
| 按当前行号删除 | `chatnet tplogin ufw delete --id 1` |
| 导出规则 | `chatnet tplogin ufw dump rules.json` |
| 合并已有备份 | `chatnet tplogin ufw load rules.json` |

导出沿用 `chattool.tplogin.ufw.v1` 格式，保存每条规则的 `spec` 和 `proto`。省略路径时写入当前目录的 `tplogin_ufw_rules.json`。文件包含内部地址和端口，应私密存放。旧备份可直接导入，默认合并模式（`--merge`）只补充缺少的规则。

批量导入时，`--delete` 删除文件中没有的规则，`--replace` 清空现有规则后从文件重建。两项互斥，均可能中断服务。只调整一个目标时请使用 `ufw update`。在程序中预览同一变更可参考 [Python 接口](api.md#tplogin)。
