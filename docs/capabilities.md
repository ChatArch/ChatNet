# 能力与接口

ChatNet 统一命令和 Python 调用，复用各平台的系统网络栈。功能存在、环境可用和实际连接成功是独立结果。

## 功能分工

| 功能 | 接口 | 额外条件 | 默认边界 |
| --- | --- | --- | --- |
| 普通 Wi-Fi 管理 | `wifi capabilities/interfaces/status/scan/profiles/connect/disconnect` | macOS CoreWLAN 或 Linux NetworkManager | 不启动 Hashcat、不要求监控模式 |
| 本机信道控制 | `wifi radio status/channel` | macOS CoreWLAN 与支持该信道的硬件 | 改信道需 `--allow-disassociate`，不保证恢复 |
| 有界接收 | `wifi observe` | 系统 libpcap、捕获权限与实际网卡能力 | 目标范围与时间/包数/字节上限；不主动断开其他客户端 |
| 候选准备 | `wifi candidates` | 已有本地词表 | 无内置下载，不在线认证 |
| 离线验证 | `wifi verify` | 合格 hc22000、候选文件、Hashcat 及计算后端 | 精确 SSID/BSSID 范围；结果中的秘密只留私有文件 |
| 网络恢复 | `recovery check/logs/run` | Linux、恢复配置、身份与管理路径保护 | 单次执行；不启用后台监控 |
| [TP-Link 路由器](tplogin.md) | `tplogin info/wan/ufw` | 兼容的管理接口、可达的管理地址和管理员凭据 | `ufw` 管理路由器端口映射。更新预览会读取设备，跳过写入 |
| 通用检查与代理 | `links/ping/ssh/services/proxy` | 相应网络可达性和显式代理配置 | 与无线认证解耦 |

`observe` 生成 PCAP，`verify` 接收已有 hc22000。当前没有 PCAP → hc22000 自动转换入口，不承诺全自动密码恢复。普通管理不自动调用这些操作。

## 平台与依赖

| 层次 | macOS | Linux |
| --- | --- | --- |
| 普通管理后端 | 系统 CoreWLAN | 已运行的 NetworkManager 和 `nmcli` |
| 首次准备 | 已安装 Swift 编译器及 Apple 开发工具 | 已由系统配置的无线驱动、服务和受管理设备 |
| 权限 | 定位授权与管理员能力分别检查 | 系统策略决定扫描/激活权限 |
| 配置与秘密 | 已有系统配置/钥匙串；不批量取密 | 已有 profile/secret agent；新 profile 仅会话有效 |
| 设备限制 | 当前国家码、频段、接口支持；身份可能不可见 | 设备必须受 NetworkManager 管理且可用 |
| 其他系统 | 不宣称支持 Windows 或其他尚无管理后端的平台 | 不自动接管独立 iwd、wpa_supplicant 或其他管理器 |

Python 运行依赖为 Python >=3.10、ChatEnv、ChatStyle、Click 和 Requests，范围由包元数据约束。pip 不提供无线驱动、macOS 定位授权、NetworkManager 服务、libpcap 捕获权限或 GPU。缺少工具时明确报告，不自动安装这些系统组件。普通连接不需要下载 Hashcat 或候选词表。

ChatNet 自有状态默认位于 `$CHATARCH_HOME/state/chatnet/`，未设置 `CHATARCH_HOME` 时回退到 `~/.chatarch`。系统配置仍归操作系统管理；不将其复制成项目秘密文件。

## 状态解释

| 观察到的情况 | 可以得出的结论 | 不能得出的结论 |
| --- | --- | --- |
| 扫描发现 AP | 当时该接口能看到公告/扫描结果 | 已知密码或能成功连接 |
| 已关联目标 | 系统完成目标关联 | Internet 一定可用 |
| SSID/BSSID 为 null | 身份不可确认，需结合系统状态/权限 | 必然已掉线或密码错误 |
| 支持 monitor 查询成功 | 可以继续尝试捕获激活 | 一定收到目标认证材料 |
| 离线合成样本命中 | 计算链可处理该样本 | 已验证现场网络密码 |

单网卡切换网络或改信道可能中断原关联。多 BSSID 不代表多张无线网卡；并发模式和可用信道取决于硬件、驱动和系统。断网后的远程救援依赖另行确认的有线或其他管理路径。

## 官方接口参考

- [NetworkManager 服务与 D-Bus](https://networkmanager.dev/docs/api/latest/NetworkManager.html) 说明系统连接管理职责；[nmcli 手册](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nmcli.html) 定义扫描、profile、权限和等待语义。
- [CoreWLAN 接口](https://developer.apple.com/documentation/corewlan/cwinterface) 提供状态、扫描与关联；[Apple 定位授权说明](https://developer.apple.com/forums/thread/732431) 解释 SSID 访问条件。
- [CoreWLAN 改信道](https://developer.apple.com/documentation/corewlan/cwinterface/setwlanchannel%28_%3A%29) 要求接口未关联；[libpcap monitor 查询](https://www.tcpdump.org/manpages/pcap_can_set_rfmon.3pcap.html) 将不支持、支持及权限错误分开。
