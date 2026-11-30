# Wi-Fi 离线候选与验证

`chatnet wifi candidates --ssid LAB-EXAMPLE --wordlist words.txt --limit 5000` 仅合并名称变体与本地词表，生成去重的 8–63 UTF-8 字节候选。`--ssid` 可重复（最多 16 个）；每网络最多 10,000 项。没有内置词表下载或在线认证。

`chatnet wifi verify --hashcat /path/to/hashcat --hashes input.hc22000 --candidates candidates.txt --ssid LAB-EXAMPLE --bssid 02:00:00:00:00:01` 只验证与显式 SSID/AP 对应的已有材料。支持 `WPA*01` PMKID 与 `WPA*02` EAPOL，拒绝未实现类型及混入其他目标的记录；结构检查不证明材料的真实性或可恢复性。

输入文件上限 2 MiB，验证材料最多 1024 行；候选文件最多 10,000 个唯一候选。JSON 不包含原始记录或口令。

`--runtime` 默认 30 秒，最大 120 秒；外层在 runtime 加 30 秒的截止时间开始终止仍在运行的进程，结果中的 `wall_limit_seconds` 记录这个截止时间，之后另有 TERM/KILL 和等待退出的清理宽限。`--device` 默认 1；`--backend auto|cuda|opencl` 可限制后端。禁用 potfile、restore 和内部 logfile，不使用 force、benchmark 或过时的手动调优参数。退出码 1 对应 `exhausted`，表示指定候选集合已耗尽；多条材料可能已有部分命中，应结合 `match_count` 和私有匹配文件判断，不能据此报告零匹配。超时、后端错误与匹配分别记录。

默认输出在 `$CHATARCH_HOME/state/chatnet/wifi/`（未设置时 `~/.chatarch/state/chatnet/wifi/`），目录 0700、文件 0600。每次验证使用独立目录，保存受限输入副本、日志及匹配文件。JSON 只报告状态、计数和路径，不打印口令。`--output-dir`/`--state-dir` 可显式指定受限输出位置。

无线观测由独立的 `wifi observe` 入口负责；离线命令不会调用它、连接网络或改变无线接口。

`wifi radio status` 只读本机无线状态。`wifi radio channel --channel 6 --allow-disassociate` 明确允许中断该接口现有连接，按系统实际支持的信道对象调节，不保证自动恢复，也不主动加入网络。

观测 `--duration` 为 1–180 秒，`--max-bytes` 为 24–16,777,216 字节（含 pcap 文件头）。公开观测入口调用 `observe_supervised`：由独立父进程设置 duration 加 15 秒的等待截止，超时后清理本次 worker 进程组，覆盖原生驱动激活或关闭阻塞的情况。底层 `observe` 只提供协作式预算，供内部实现和 stub 测试使用。`observe` 正常结束、超时或中断后均不自动重新连接原网络，也不执行无线关联恢复。
