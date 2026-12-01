# Wi-Fi 管理

通过操作系统管理一个已知网络。普通管理不下载词表、不尝试口令列表、不启动抓包或 Hashcat。

| 任务 | 命令 | 结果与副作用 |
| --- | --- | --- |
| 检查系统后端 | `wifi capabilities` | 工具、设备与限制；不修改网络 |
| 列出无线接口 | `wifi interfaces` | 不把有线接口当作 Wi-Fi |
| 查看关联 | `wifi status` | 系统状态；不是 Internet 测试 |
| 发现网络 | `wifi scan` | 请求系统扫描，可能发送探测帧 |
| 查看保存配置 | `wifi profiles` | 只读取元数据，不读取密码 |
| 连接一个目标 | `wifi connect` | 可能替换当前关联，随后核对目标 |
| 断开指定接口 | `wifi disconnect` | 需显式接口，保留保存配置 |

## 参数与默认值

| 参数 | 适用命令 | 契约 |
| --- | --- | --- |
| `--interface` | status / scan / profiles / connect | 省略时只允许自动选择唯一无线接口 |
| `--interface` | disconnect | 必填；不修改有线接口 |
| `--ssid` | scan | 可选的精确名称筛选 |
| `--ssid` / `--profile` | connect | 二选一；SSID 最多 32 个 UTF-8 字节，拒绝控制字符 |
| `--bssid` | connect | 可选精确 AP；仅用于 SSID 连接，不用于 profile 激活 |
| `--password-stdin` | connect | 读取一行口令；不能与 profile 或 open 组合 |
| `--open` | connect | 显式连接未加密网络，不接受口令 |
| `--timeout` | connect / disconnect | 默认分别 30 / 15 秒，范围 1–120 秒 |
| `-i` / `-I` | connect | 强制交互 / 禁止交互；口令隐藏输入 |

默认自动交互遵循 ChatStyle 与 `CHATARCH_AUTO_PROMPT`。机器调用应使用 `-I`，缺少凭据时明确失败，避免等待输入。口令由系统后端进一步验证；不能根据一次格式检查断言认证协议兼容。

管理入口接受 1–1024 个 UTF-8 字节且不含控制字符的已知口令，再由后端按认证类型校验。WPA2-PSK 使用 8–63 字节口令或 64 位十六进制 PSK；SAE 可以使用较短口令。这里的输入规则与 [离线候选](wifi.md) 的 WPA2 长度限制不同。

## 平台行为

### macOS

使用系统 CoreWLAN；首次需要已安装的 Swift 编译器构建辅助程序，缓存放在 ChatArch 私有状态目录。没有编译器时报告依赖缺失，不自动下载开发工具。

`--profile` 使用已保存的 SSID 名称，由系统正常连接入口复用凭据；不提取钥匙串秘密。已有企业网络能否激活由其系统配置和权限决定，ChatNet 不新建企业认证或证书策略。新 SSID 连接支持已知 Personal 口令或显式开放网络。

定位授权可能使 SSID/BSSID 不可见。CoreWLAN 请求完成但无法确认目标身份时，结果为 `association_unverified`、`target_identity_verified=false`，并保留实际空字段；CLI 退出码为 2，不把请求成功当成确认连接。ChatNet 不显式写入钥匙串；操作系统自身的保存行为不由此保证。

断开后也可能返回 `disassociation_unverified`，CLI 退出 2，不能当成已经确认断开。macOS 整次操作的 deadline 是开始终止的时间点，进程回收另有宽限；系统已接受的请求不保证能被撤销，超时后仍需回读状态。

### Linux

需要运行中的 NetworkManager、`nmcli` 和受其管理的可用无线接口。保存配置可按名称或 UUID 选择；同名歧义必须改用唯一 UUID。新网络需扫描可见，支持显式开放、WPA2-PSK 或 SAE；企业网络仅激活已有配置，不调整证书验证策略。

新建配置采用 `save no`、`autoconnect no` 和口令 `not-saved` 策略，仅用于当前系统会话。口令经匿名内存文件描述符交给 `nmcli`，需要 Linux memfd 和 `/proc/self/fd`；不放进 argv、环境变量或磁盘文件。既有配置不编辑、不删除；与新口令策略冲突时报告 `secret_policy_conflict`。

激活后核对实际接口状态与目标 profile/SSID/BSSID。匹配失败是 `verification_failed`，不算成功。已在目标上时可返回 `already_connected`，但 `password_verification_performed=false`；这不是对新输入口令的检验。超时可能留下仍由系统继续处理的激活请求，应重新查询状态，不自动重启 NetworkManager。

Linux 的 `--timeout` 是激活预算，前后元数据操作共享 timeout 加 15 秒的总预算；失败时仅清理本次新建的临时配置，另有最多 10 秒宽限。参数不是所有路径的严格总耗时上限，也不能终止已经交给系统服务的所有操作。

## 成功、未知和错误

| 结果 | 解释 |
| --- | --- |
| `connected` | 后端完成并确认目标关联；Internet 可用性另测 |
| `already_connected` | 已处于目标连接；不证明重新认证了输入口令 |
| `association_unverified` | 系统请求后仍无法确认身份，CLI 退出 2 |
| 后端/权限/超时错误 | 非零退出；不能统一解释为密码错误 |
| `capabilities.available=false` | 能力描述命令正常返回，但环境不满足操作条件 |

如要正常恢复此前连接，使用确认过的系统 profile；切回信道、关闭抓包和退出进程都不能替代关联复查。[能力与接口](capabilities.md) 列出系统依赖，[Python 接口](api.md) 提供同一逻辑的可编程入口。
