# 快速开始

先选择目标，再执行对应命令；下列示例不会把普通连接与离线口令验证串成一个自动流程。

<div class="grid cards" markdown>

- **查看环境**

    [检查能力、接口与状态](#inspect-environment)，不改变关联。

- **连接已有配置**

    [复用系统保存的配置](#saved-profile)，不读取保存密码。

- **连接新网络**

    [输入一个已知口令](#known-network)，不尝试密码列表。

- **通用诊断**

    [检查链接或恢复状态](#network-tools)，按需要运行独立工具。

</div>

## 检查环境 { #inspect-environment }

```sh
python -m pip install ChatNet
chatnet wifi capabilities
chatnet wifi interfaces
chatnet wifi status
chatnet wifi profiles
```

只有一个无线接口时可省略 `--interface`；多个接口必须明确选择。`capabilities` 的 `available=false` 表示后端或设备条件不足，不代表安装失败。扫描是独立动作，可能发送探测请求：

```sh
chatnet wifi scan
```

## 复用已有配置 { #saved-profile }

从 `profiles` 的真实结果选择标识。下面的 `Office WiFi` 是示例配置名，执行前替换；Linux 有同名配置时使用 UUID。

```sh
chatnet wifi connect --profile 'Office WiFi' --timeout 30 -I
chatnet wifi status
```

`--profile` 复用系统凭据，不能同时提供新口令、`--bssid` 或 `--open`。连接可能切换当前 Wi-Fi；远程操作先确认独立管理路径。

## 连接已知网络 { #known-network }

把示例 SSID 替换为授权目标。终端中的 `-i` 使用 ChatStyle 隐藏口令输入；不要将口令写在命令行、示例文件或 shell 历史中。

```sh
chatnet wifi connect --ssid 'Office WiFi' --timeout 30 -i
```

自动化用 `--password-stdin -I`，由受控凭据提供者通过标准输入传入一行口令；该开关要求重定向输入，不接受终端明文录入。开放网络必须显式使用 `--open`。如果系统已有配置与新口令保存策略冲突，使用原 profile 或在系统管理器中更新，不覆盖已有凭据。

连接返回 `connected` 或 `already_connected` 才是正常成功状态；目标身份无法确认时退出码为 2。已连接到目标不表示重新校验了输入口令，Internet 可达性需单独检查。

断开必须指定真实无线接口，保留已有配置。例如在确认接口为 `wlan0` 的 Linux 上：

```sh
chatnet wifi disconnect --interface wlan0 --timeout 15
```

## 查询路由器上联地址

已配置 ChatEnv `TPLink` 的用户可直接运行以下只读命令。首次使用请先[配置路由器](tplogin.md)。

```sh
chatnet tplogin wan -I
chatnet tplogin wan --json -I
chatnet tplogin ufw status
```

`wan` 输出路由器从上级网络获得的 IPv4 地址，可能是私网地址。`ufw status` 显示这台路由器的端口映射。

## 通用网络工具 { #network-tools }

```sh
chatnet links --url https://example.com
chatnet proxy autostart print --help
chatnet recovery check --json-output
chatnet recovery logs --json-output --limit 5
```

`recovery check` 需要已有的 [恢复配置](recovery.md)；不带 `--execute` 的恢复流程不会执行网络修改。代理服务、端口扫描与恢复是独立工具，完整参数见 [CLI 树](cli-tree.md)。[观测与离线验证](wifi.md) 需要各自的输入与系统能力，不是连接 Wi-Fi 的必经步骤。
