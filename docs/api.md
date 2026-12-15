# Python 接口

CLI 是可复用函数的薄适配层。直接调用相同接口可获得结构化结果，不必解析终端文字或把口令放进子进程参数。

## 普通 Wi-Fi 管理

以下函数定义于 `chatnet.wifi_manage`，也从 `chatnet` 顶层导出：

| 函数 | 主要参数 | 行为 |
| --- | --- | --- |
| `wifi_capabilities()` | 无 | 查询后端、依赖和限制，不修改网络 |
| `list_wifi_interfaces()` | 无 | 返回 `interfaces` 列表 |
| `wifi_status(interface=None)` | 可选接口 | 读取关联状态 |
| `scan_wifi(interface=None, *, ssid=None)` | 可选精确名称 | 请求系统扫描，返回 `networks` |
| `list_wifi_profiles(interface=None)` | 可选接口 | 返回无密码的 `profiles` 元数据 |
| `connect_wifi(interface=None, *, ssid=None, profile=None, password=None, bssid=None, timeout=30, open_network=False)` | 一个目标及可选受控凭据 | 连接并复查；不尝试候选列表 |
| `disconnect_wifi(interface, *, timeout=15)` | 必填无线接口 | 断开并保留保存配置 |

```python
from chatnet.wifi_manage import wifi_capabilities, list_wifi_interfaces, wifi_status
from chatnet.wifi_common import WifiError

capabilities = wifi_capabilities()
if capabilities["available"]:
    try:
        interfaces = list_wifi_interfaces()["interfaces"]
        if len(interfaces) == 1:
            state = wifi_status(interfaces[0]["interface"])
    except WifiError as error:
        print(error.code)
```

函数返回字典，系统后端可附带不同状态字段；不要假定 macOS 一定能读取身份。错误使用 `WifiError.code` 分类。Python 调用者必须与 CLI 一样检查连接 `status`；函数返回 `association_unverified` 不会自动变成 Python 异常，CLI 会把它转为退出码 2。已连接不代表重新验证 `password`。

`password` 参数只接受调用者受控内存中的已知凭据。不要记录参数或自行捕获原始系统命令输出。`profile` 与新口令、BSSID、开放网络标志互斥；[平台行为](wifi-management.md) 说明系统保存语义。

CLI 已接入有界中断清理；库接口不改变宿主信号处理器，Python 调用者负责宿主生命周期。

## TP-Link 路由器 { #tplogin }

`TPLogin()` 读取 [ChatEnv 的 TPLink 配置](tplogin.md)。下面的示例读取 WAN 状态并预览一条映射，运行前请替换规则名和示例地址。

```python
from chatnet import TPLogin

router = TPLogin()
wan_ip = router.get_wan_status()["ipaddr"]
preview = router.update_virtual_server(
    name="redirect_1",
    src_port_start=8443,
    src_port_end=None,
    dest_ip="192.0.2.30",
    dest_port=443,
    dry_run=True,
)
if preview["changed"]:
    print(preview["before"], preview["after"])
```

| 方法 | 行为 |
| --- | --- |
| `get_device_info()` | 获取选定的设备信息 |
| `get_wan_status()` | 返回含 `ipaddr` 的字典，字段范围与 `wan --json` 一致 |
| `list_virtual_servers()` | 列出规范化的规则，用 `name` 选定更新目标 |
| `add_virtual_server(src_port_start, src_port_end, dest_ip, dest_port, proto="all")` | 添加映射 |
| `delete_virtual_server(name)` | 删除指定映射 |
| `update_virtual_server(name, src_port_start, src_port_end, dest_ip, dest_port, proto=None, *, dry_run=False)` | 预览或原位更新一条映射 |

单端口传 `src_port_end=None`。更新时 `proto=None` 保留原协议。结果字典中的 `before` 和 `after` 是修改前的规则与目标规则，`changed` 表示两者有差异，`dry_run` 表示是否预览。只有存在差异且 `dry_run=False` 才写入并回读核对。

参数或映射冲突会引发 `ValueError`。设备通信、WAN 地址读取或写入核对失败时捕获 `chatnet.TPLoginError`。写入结果不明时应重新读取规则。

## 独立的观测与离线接口

| 模块与函数 | 用途 |
| --- | --- |
| `chatnet.wifi_audit.build_candidates` | 由本地词表与名称规则生成有限候选 |
| `chatnet.wifi_audit.verify_candidates` | 有界验证已有 hc22000，秘密结果保留私有文件 |
| `chatnet.wifi_capture.observe_supervised` | 带父进程监督的公开接收接口 |
| `chatnet.wifi_radio.radio_operation` | macOS 状态与显式允许解除关联的信道操作 |

`observe` 是底层协作式接收函数，调用者应使用 `observe_supervised` 获得原生阻塞时的监督与清理。以上接口不自动执行 PCAP 转换或关联恢复。具体上限见 [观测与离线验证](wifi.md)。

## 既有通用接口

`chatnet.scanner`、`chatnet.link_check`、`chatnet.service_urls`、`chatnet.portal` 和代理模块继续提供扫描、链接/服务检查、URL、会话与代理能力。`chatnet.recovery` 和 `chatnet.recovery_state` 负责受控恢复及持久事件，使用说明见 [离线网络恢复](recovery.md)。
