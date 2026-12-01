# Wi-Fi 观测与离线验证

普通查看、扫描和连接请使用 [Wi-Fi 管理](wifi-management.md)。这里的操作是独立可选层，不会作为连接流程自动运行。

| 目的 | 入口 | 必要输入 |
| --- | --- | --- |
| 准备有限候选 | `wifi candidates` | 授权名称与已有本地词表 |
| 接收目标流量 | `wifi observe` | 无线接口、目标名称与有界预算 |
| 查看或调整本机信道 | `wifi radio` | macOS 接口；改信道须显式允许解除关联 |
| 验证已有材料 | `wifi verify` | 合格 hc22000、候选、精确 SSID/BSSID 和 Hashcat |

`observe` 产物是 PCAP，`verify` 接收已有 hc22000；当前没有自动转换入口。公告帧、目标发现和结构检查都不证明已取得可用认证材料，不能将 PCAP 改名后交给验证器。

## 候选与材料

`chatnet wifi candidates --ssid LAB-EXAMPLE --wordlist words.txt --limit 5000` 仅合并名称变体与本地词表，生成去重的 8–63 UTF-8 字节候选。`--ssid` 可重复（最多 16 个）；每网络最多 10,000 项。没有内置词表下载或在线认证。

`chatnet wifi verify` 必须提供实际存在的 `--hashcat`、`--hashes`、`--candidates` 文件和精确 `--ssid`/`--bssid`，只验证目标对应的已有材料。支持 `WPA*01` PMKID 与 `WPA*02` EAPOL，拒绝未实现类型及混入其他目标的记录；结构检查不证明材料的真实性或可恢复性。

输入文件上限 2 MiB，验证材料最多 1024 行；候选文件最多 10,000 个唯一候选。JSON 不包含原始记录或口令。

## 计算预算与结果

`--runtime` 默认 30 秒，最大 120 秒；外层在 runtime 加 30 秒的截止时间开始终止仍在运行的进程，结果中的 `wall_limit_seconds` 记录这个截止时间，之后另有 TERM/KILL 和等待退出的清理宽限。`--device` 默认 1；`--backend auto|cuda|opencl` 可限制后端。禁用 potfile、restore 和内部 logfile，不使用 force、benchmark 或过时的手动调优参数。Hashcat 退出码 1 对应 `exhausted`，表示指定候选集合已耗尽；多条材料可能已有部分命中，应结合 `match_count` 和私有匹配文件判断，不能据此报告零匹配。超时、后端错误与匹配分别记录。ChatNet 对正常 `matched`/`exhausted` 结果退出 0，因此不能只依据 CLI 退出码宣称命中。

默认输出在 `$CHATARCH_HOME/state/chatnet/wifi/`（未设置时 `~/.chatarch/state/chatnet/wifi/`），目录 0700、文件 0600。每次验证使用独立目录，保存受限输入副本、日志及匹配文件。JSON 只报告状态、计数和路径，不打印口令。`--output-dir`/`--state-dir` 可显式指定受限输出位置。

## 无线观测与恢复边界

无线观测由独立的 `wifi observe` 入口负责；离线命令不会调用它、连接网络或改变无线接口。

`wifi radio status` 只读本机无线状态。`wifi radio channel --channel 6 --allow-disassociate` 明确允许中断该接口现有连接，按系统实际支持的信道对象调节，不保证自动恢复，也不主动加入网络。

观测 `--duration` 默认 120 秒、范围 1–180 秒；`--max-packets` 默认及上限 100,000；`--max-bytes` 默认 16,777,216，范围 24–16,777,216 字节（含 PCAP 文件头）。公开入口由独立父进程设置 duration 加 15 秒的等待截止，超时后清理本次接收进程组，覆盖原生驱动激活或关闭阻塞。`--monitor` 可能中断本机接口。正常结束、超时或中断后均不自动重新连接原网络，也不执行关联恢复；检查 `cleanup_complete` 并单独回读无线状态。[Python 接口](api.md) 说明可复用调用边界。
