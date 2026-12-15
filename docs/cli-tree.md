# CLI 树

ChatNet 使用共享的 `chatstyle.add_tree_option()` 从真实 Click 注册表生成命令树。`chatnet --tree` 包含参数签名，`chatnet --tree-brief` 保留相同节点和说明但省略签名。

## 顶层入口

```console
chatnet
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── links  # Check URLs; reads local paths and sends HTTP requests.
├── ping  # Scan hosts with ICMP; sends network traffic and may write --output.
├── proxy  # Run explicit proxy helpers; credentials stay masked.
├── recovery  # Diagnose and recover locally; settings come from ChatEnv.
├── services  # Check browser services; sends requests and redacts Chromium tokens.
├── ssh  # Scan TCP ports; sends network traffic and may write --output.
├── tplogin  # Read TP-Link router status and manage port forwarding.
└── wifi  # Manage system Wi-Fi, observe scoped traffic and verify offline candidates.
```

| 任务 | 指南 |
| --- | --- |
| 连接与查看无线网络 | [Wi-Fi 管理](wifi-management.md) |
| 查询 WAN 和管理端口映射 | [TP-Link 路由器](tplogin.md) |
| 观测与离线材料验证 | [观测与离线验证](wifi.md) |
| 网络恢复与持久事件 | [离线网络恢复](recovery.md) |
| Python 调用与系统条件 | [接口](api.md)、[能力](capabilities.md) |

## 完整树

```text
chatnet
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── links [--path PATH-VALUE] [--glob GLOBS] [--url URLS] [--filter FILTER-REGEX] [--timeout TIMEOUT]  # Check URLs; reads local paths and sends HTTP requests.
├── ping [--network NETWORK] [--concurrency CONCURRENCY] [--output OUTPUT]  # Scan hosts with ICMP; sends network traffic and may write --output.
├── proxy  # Run explicit proxy helpers; credentials stay masked.
│   ├── autostart  # Create non-sudo user systemd autostart artifacts.
│   │   ├── install [--service-name SERVICE-NAME] [--bind BIND] [--port PORT] [--allow-cidr ALLOW-CIDR] [--user USERNAME] [--env-file ENV-FILE] [--python PYTHON-BIN] [--enable] [--interactive]  # Write a user systemd unit and optionally enable it.
│   │   └── print [--service-name SERVICE-NAME] [--bind BIND] [--port PORT] [--allow-cidr ALLOW-CIDR] [--user USERNAME] [--env-file ENV-FILE] [--python PYTHON-BIN] [--interactive]  # Render a user systemd unit; read-only text output.
│   ├── check [--proxy-url PROXY-URL] [--url TARGET-URL] [--user USERNAME] [--password PASSWORD] [--expect-status EXPECT-STATUS] [--timeout TIMEOUT] [--show-body] [--interactive]  # Check a URL via proxy; sends a request and redacts the proxy URL.
│   └── serve [--bind BIND] [--port PORT] [--allow-cidr ALLOW-CIDR] [--user USERNAME] [--password PASSWORD] [--timeout TIMEOUT] [--interactive]  # Serve a forward proxy; long-running listener with no secret output.
├── recovery  # Diagnose and recover locally; settings come from ChatEnv.
│   ├── check [--json-output]  # Check the configured link; never change network state.
│   ├── logs [--limit LIMIT] [--status STATUS] [--incident-id INCIDENT-ID] [--json-output]  # Read retained private recovery events; never inspect hardware.
│   └── run [--execute] [--json-output]  # Plan a recovery, or execute it with safety and budget checks.
├── services [--chromium-url CHROMIUM-URL] [--chromium-token CHROMIUM-TOKEN] [--chromedriver-url CHROMEDRIVER-URL] [--playwright-url PLAYWRIGHT-URL] [--timeout TIMEOUT]  # Check browser services; sends requests and redacts Chromium tokens.
├── ssh [--input INPUT-FILE] [--network NETWORK] [--port PORT] [--concurrency CONCURRENCY] [--output OUTPUT]  # Scan TCP ports; sends network traffic and may write --output.
├── tplogin  # Read TP-Link router status and manage port forwarding.
│   ├── info [--interactive]  # Show router device information as JSON.
│   ├── ufw  # Manage the router's virtual server rules.
│   │   ├── add [RULE-SPEC] [--proto PROTO] [--interactive]  # Add a rule in OUT_PORT:LOCAL_IP:IN_PORT format. Port ranges use START-END.
│   │   ├── delete [--name NAME] [--id RULE-ID] [--interactive]  # Delete one rule by name or row number.
│   │   ├── dump [PATH] [--interactive]  # Export forwarding rules as a portable JSON backup.
│   │   ├── load <PATH> [--merge] [--delete] [--replace] [--interactive]  # Load a JSON backup. Validate the full plan before writing to the router.
│   │   ├── status [--interactive]  # List virtual server rules.
│   │   └── update [RULE-SPEC] [--name NAME] [--proto PROTO] [--dry-run] [--interactive]  # Update one named rule in OUT_PORT:LOCAL_IP:IN_PORT format.
│   └── wan [--json] [--interactive]  # Print the router's WAN IPv4 address.
└── wifi  # Manage system Wi-Fi, observe scoped traffic and verify offline candidates.
    ├── candidates [--ssid SSIDS] [--wordlist WORDLIST] [--output-dir OUTPUT-DIR] [--limit LIMIT]  # Prepare bounded guesses from SSID variants and a local wordlist.
    ├── capabilities  # Describe OS backends and requirements; no downloads or network changes.
    ├── connect [--interface INTERFACE] [--ssid SSID] [--profile PROFILE] [--bssid BSSID] [--password-stdin] [--open] [--timeout TIMEOUT] [--interactive]  # Connect one network; may interrupt Wi-Fi and uses the OS credential path.
    ├── disconnect [--interface INTERFACE] [--timeout TIMEOUT]  # Disconnect this Wi-Fi interface while retaining its saved profiles.
    ├── interfaces  # List wireless interfaces without reading credentials.
    ├── observe [--interface INTERFACE] [--target-ssid TARGET-SSIDS] [--duration DURATION] [--monitor] [--output-dir OUTPUT-DIR] [--max-packets MAX-PACKETS] [--max-bytes MAX-BYTES]  # Observe bounded scoped traffic without active disconnection.
    ├── profiles [--interface INTERFACE]  # List saved network metadata, never saved passwords.
    ├── radio  # Inspect or explicitly retune a supported local wireless radio.
    │   ├── channel [--interface INTERFACE] [--channel CHANNEL] [--allow-disassociate] [--state-dir STATE-DIR]  # Retune a radio, interrupting association without guaranteed restoration.
    │   └── status [--interface INTERFACE] [--state-dir STATE-DIR]  # Read the current radio status without changing association.
    ├── scan [--interface INTERFACE] [--ssid SSID]  # Request a system Wi-Fi scan; may transmit probe requests.
    ├── status [--interface INTERFACE]  # Read association status; does not test Internet access.
    └── verify [--hashcat HASHCAT] [--hashes HASHES] [--candidates CANDIDATE-FILE] [--ssid SSID] [--bssid BSSID] [--runtime RUNTIME] [--state-dir STATE-DIR] [--device DEVICE] [--backend BACKEND]  # Verify scoped existing hc22000 records; never authenticate online.
```

## 简版树

```text
chatnet
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── links  # Check URLs; reads local paths and sends HTTP requests.
├── ping  # Scan hosts with ICMP; sends network traffic and may write --output.
├── proxy  # Run explicit proxy helpers; credentials stay masked.
│   ├── autostart  # Create non-sudo user systemd autostart artifacts.
│   │   ├── install  # Write a user systemd unit and optionally enable it.
│   │   └── print  # Render a user systemd unit; read-only text output.
│   ├── check  # Check a URL via proxy; sends a request and redacts the proxy URL.
│   └── serve  # Serve a forward proxy; long-running listener with no secret output.
├── recovery  # Diagnose and recover locally; settings come from ChatEnv.
│   ├── check  # Check the configured link; never change network state.
│   ├── logs  # Read retained private recovery events; never inspect hardware.
│   └── run  # Plan a recovery, or execute it with safety and budget checks.
├── services  # Check browser services; sends requests and redacts Chromium tokens.
├── ssh  # Scan TCP ports; sends network traffic and may write --output.
├── tplogin  # Read TP-Link router status and manage port forwarding.
│   ├── info  # Show router device information as JSON.
│   ├── ufw  # Manage the router's virtual server rules.
│   │   ├── add  # Add a rule in OUT_PORT:LOCAL_IP:IN_PORT format. Port ranges use START-END.
│   │   ├── delete  # Delete one rule by name or row number.
│   │   ├── dump  # Export forwarding rules as a portable JSON backup.
│   │   ├── load  # Load a JSON backup. Validate the full plan before writing to the router.
│   │   ├── status  # List virtual server rules.
│   │   └── update  # Update one named rule in OUT_PORT:LOCAL_IP:IN_PORT format.
│   └── wan  # Print the router's WAN IPv4 address.
└── wifi  # Manage system Wi-Fi, observe scoped traffic and verify offline candidates.
    ├── candidates  # Prepare bounded guesses from SSID variants and a local wordlist.
    ├── capabilities  # Describe OS backends and requirements; no downloads or network changes.
    ├── connect  # Connect one network; may interrupt Wi-Fi and uses the OS credential path.
    ├── disconnect  # Disconnect this Wi-Fi interface while retaining its saved profiles.
    ├── interfaces  # List wireless interfaces without reading credentials.
    ├── observe  # Observe bounded scoped traffic without active disconnection.
    ├── profiles  # List saved network metadata, never saved passwords.
    ├── radio  # Inspect or explicitly retune a supported local wireless radio.
    │   ├── channel  # Retune a radio, interrupting association without guaranteed restoration.
    │   └── status  # Read the current radio status without changing association.
    ├── scan  # Request a system Wi-Fi scan; may transmit probe requests.
    ├── status  # Read association status; does not test Internet access.
    └── verify  # Verify scoped existing hc22000 records; never authenticate online.
```

## 无线管理与独立审计工具

```console
chatnet wifi
├── candidates  # Prepare bounded guesses from SSID variants and a local wordlist.
├── capabilities  # Describe OS backends and requirements; no downloads or network changes.
├── connect  # Connect one network; may interrupt Wi-Fi and uses the OS credential path.
├── disconnect  # Disconnect this Wi-Fi interface while retaining its saved profiles.
├── interfaces  # List wireless interfaces without reading credentials.
├── observe  # Observe bounded scoped traffic without active disconnection.
├── profiles  # List saved network metadata, never saved passwords.
├── radio  # Inspect or explicitly retune a supported local wireless radio.
│   ├── channel  # Retune a radio, interrupting association without guaranteed restoration.
│   └── status  # Read the current radio status without changing association.
├── scan  # Request a system Wi-Fi scan; may transmit probe requests.
├── status  # Read association status; does not test Internet access.
└── verify  # Verify scoped existing hc22000 records; never authenticate online.
```

普通管理使用系统连接路径；扫描可能发探测请求，连接/断开会影响关联。观测、候选和离线验证分别显式执行，不因 `connect` 自动启动。

## 显式代理

```console
chatnet proxy
├── autostart  # Create non-sudo user systemd autostart artifacts.
│   ├── install  # Write a user systemd unit and optionally enable it.
│   └── print  # Render a user systemd unit; read-only text output.
├── check  # Check a URL via proxy; sends a request and redacts the proxy URL.
└── serve  # Serve a forward proxy; long-running listener with no secret output.
```

服务为显式代理；`print` 只生成配置，`install` 写入自启动入口。代理认证值不进入普通输出。

## 单次恢复

```console
chatnet recovery
├── check  # Check the configured link; never change network state.
├── logs  # Read retained private recovery events; never inspect hardware.
└── run  # Plan a recovery, or execute it with safety and budget checks.
```

`check` 诊断，`logs` 读私有事件，`run --execute` 才执行受控恢复；没有新增后台看门狗。

## 更新与验收

完整树与简版树必须分别匹配真实命令注册表。新增命令时同时更新帮助、双语文档、Python 接口和安装产物验收；树中的密码/令牌选项只显示名称，不能包含值。未实现的平台或命令不伪装成可用入口。
