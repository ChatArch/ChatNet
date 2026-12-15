# 更新记录

## 0.2.7 - 2026-12-15

### 迁移

- 将 ChatTool 的 TP-Link 设备信息、端口映射查询、增删和批量导入导出迁入 `chatnet tplogin`。Python 入口改为 `from chatnet import TPLogin`。沿用 ChatEnv `TPLink` 配置、`tplink` 和 `tplogin` 别名及旧版 JSON 规则备份。

### 新增

- `chatnet tplogin wan` 默认只输出 WAN IPv4，`--json` 和 `TPLogin.get_wan_status()` 只返回允许的状态字段。
- `chatnet tplogin ufw update` 和 `TPLogin.update_virtual_server()` 支持按名称预览并更新单条映射。省略协议时保留原值，仅写入变化的字段并回读核对。预览和配置相同时均跳过写入。

## 0.2.6 - 2026-12-01

### 新增

- 增加统一的 Wi-Fi 能力、接口、状态、扫描、保存配置、连接和断开命令，以及可直接复用的 Python 管理接口；macOS 使用 CoreWLAN，Linux 使用 NetworkManager。
- 口令仅经隐藏交互或标准输入提供；保存配置复用原凭据，不接受口令覆盖。Linux 新配置仅在会话内有效、关闭自动连接并禁止保存新口令；企业网络仅复用已有系统配置。
- 增加 `wifi candidates/verify`，使用本地词表、严格 SSID/AP 范围和有界 hc22000 输入；运行态归 ChatArch 私有目录，计算受进程组时限约束。
- 增加 `wifi observe` 与 `wifi radio status/channel`；接收带父进程监督，改信道须明确允许解除关联，不保证自动恢复。PCAP 到 hc22000 暂无自动转换入口。
- 增加双语管理指南、快速开始、平台能力表与 Python 接口说明；实际完整树和简版树覆盖新命令，构建 wheel 与公开安装验收加入 Wi-Fi 帮助和能力检查。

### 结果与边界

- 将候选耗尽、部分命中、计算后端错误和超时区分，普通 JSON 不输出恢复出的密码。
- 将关联确认与 Internet 可达性分开；系统隐藏目标身份时不宣称连接成功，连接返回未确认状态时 CLI 退出 2。
- 普通管理不安装驱动或后台服务，不依赖 Hashcat 或监控模式，也不执行在线字典试登。

## 0.2.5 - 2026-10-14

### 修正

- 缓存设备身份改用忽略 `DRIVER` 绑定字段的版本化指纹；同一物理设备失去驱动和无线接口后，仍可在完整保护条件下尝试恢复。旧缓存仅在原始指纹可由已核验模块的唯一注册驱动精确重建时迁移，保留既有预算及事件历史；无法核验时继续拒绝修改。
- 模块加载与 udev 等待结束后，先核验原设备实例、唯一驱动绑定及目标无线接口，再激活连接。探测未成功即记录 `device-ready` 失败，不误报恢复。

## 0.2.4 - 2026-10-10

### 新增

- 增加通过 ChatEnv 配置的本地诊断与显式单次恢复，保留冷却、滑动窗口预算及并发锁。
- 增加持久事件：故障观察、阻止和错误、尝试、每阶段开始/结束、复测与恢复确认，关联 incident、attempt 和 run，提供有界分段保留。
- 增加可调用的 `read_recovery_logs()` 与 `chatnet recovery logs`，支持有界查询、状态/incident 过滤和 JSON 输出。
- 增加仅基于先前内核核验身份的缺失接口恢复；未知设备、空指纹、共享模块及不安全管理路径一律拒绝操作。
- 将用户级恢复 oneshot/timer 基础设施随包发布，并在既有 CI 中验证独立 wheel 与真实公开 PyPI 安装。

### 修正

- 健康空操作、检查失败和阻止也记录真实结果；`check` 和预演仍不修改恢复状态。
- 将选定保存连接与实际活动连接 UUID 分开，复测必须确认尝试目标已活动，且物理实例、指纹和 profile 身份一致，避免误报恢复。
- `recovered_at` 只取成功复测的实际完成时间；被中断的阶段和尝试保留未完成记录，不倒推成功。
- 修改网络前验证全部保留历史；拒绝损坏或不安全记录、非普通文件、数字溢出和过深 JSON，保留可识别的旧格式记录及原预算。
- 保持恢复离线且单次执行，不重启主机或 NetworkManager，不读取/更改 Wi-Fi 凭据，不新增后台看门狗。

## 0.2.3 - 2026-08-22

### Added

- Add `chatnet --tree-brief` and registry-backed full/brief tree contract tests.
- Add installed editable and built-wheel CLI readbacks to the Python 3.10-3.12 CI matrix.

### Changed

- Replace the package-local tree renderer with ChatStyle `add_tree_option()`.
- Align runtime bounds to `chatstyle>=0.2.0,<0.3.0` and `chatenv>=0.2.10,<0.3.0`.
- Document command side effects and secret-output boundaries in both registered tree views.
- Guard tag publication so the tagged commit must belong to the `master` default branch.

## 0.2.2 - 2026-08-11

### Added

- Add top-level `chatnet --tree` generated from the registered Click command surface.
- Add CLI tree documentation and tests covering `ping`, `ssh`, `links`, `services`, and nested `proxy` commands.

### Changed

- Align docs metadata with the ChatArch docs domain and strict-build dependency bounds.
- Match the PyPI Trusted Publisher `(Any)` environment by removing the workflow-level `pypi` environment.
- Raise the ChatEnv dependency floor to the currently released `0.2.4` line.

## 0.2.1 - 2026-06-29

### Added

- Add `chatnet proxy serve` for non-sudo explicit HTTP/HTTPS CONNECT forward proxy serving with CIDR allowlist and optional Basic auth.
- Add `chatnet proxy check` for validating target URLs through an explicit proxy.
- Add `chatnet proxy autostart print|install` for non-sudo user systemd autostart templates.
- Add reusable `chatnet.forward_proxy` helpers so the proxy server can be embedded from Python without going through the CLI.
- Add ChatEnv provider metadata for `CHATNET_PROXY_*` values and ChatStyle `-i/-I` input resolution for new proxy commands.

## 0.2.0 - 2026-06-27

### Changed

- Refactor ChatNet into the generic ChatArch network helper layer.
- Replace the ECNU-specific `chatnet ecnu` application surface with generic network commands:
  - `chatnet ping`
  - `chatnet ssh`
  - `chatnet links`
  - `chatnet services`
- Slim package dependencies to generic runtime requirements: `click` and `requests`.
- Update README and docs to describe ChatNet as an application-neutral network foundation package.

### Added

- Add `chatnet.scanner` for ping and TCP port scanning helpers.
- Add `chatnet.link_check` for URL extraction, URL checks, and service health checks.
- Add `chatnet.service_urls` for service URL normalization and token query handling.
- Add `chatnet.portal` for reusable browser-like session/cookie state, HTML table parsing, and request/curl preview helpers.
- Add `chatnet.mcp` for MCP registration of generic network scan helpers.

### Removed

- Remove ECNU application-layer modules from ChatNet:
  - `src/chatnet/ecnu/*`
  - `src/chatnet/config.py`
  - ECNU docs and ECNU mock CLI tests.
- Remove ECNU-specific dependencies from ChatNet. ECNU login/session/visitor/CAPTCHA behavior moves to the separate ChatECNU package and should depend on this ChatNet line after release.

## 0.1.2

### Changed

- Prepare `0.1.2` release in the feature PR so the post-merge tag can publish a continuous next-patch version.
- Remove the unused top-level `chatnet hello` template command so the CLI only exposes real product functionality.
- Add a non-network `ECNUConfig.test()` implementation so `chatenv test -t ecnu` validates the installed provider without raising `NotImplementedError`.
- Trim the default `chatnet ecnu --help` surface by hiding advanced/sensitive diagnostics such as `login-init`, `cookie-header`, `selftest`, low-level state/cookie options, and `visitor lock`.
- Add `chatnet ecnu status` as the user-facing redacted session/status command while keeping `session-info` as a hidden compatibility alias.
- Make `chatnet ecnu login` the primary OCR-backed login entrypoint, keep `login-auto` as a hidden compatibility alias, and move log queries under hidden `debug` commands.
- Switch user-facing ECNU commands to human-readable summaries by default with opt-in `--json` output.
- Add `chatnet ecnu visitor default` plus `ECNU_VISITOR_PASSWORD1`, `ECNU_VISITOR_PASSWORD2`, and `ECNU_VISITOR_REMARK` for deterministic default visitor provisioning.
- Refactor ECNU login input resolution so manual and auto login share the same credential handling path.

## 0.1.1 - 2026-06-15

### Added

- Add `chatnet ecnu` commands for ECNU portal login, session inspection, log queries, and visitor account management.
- Add optional `captcha` extra for OCR-backed `chatnet ecnu login-auto`.
- Add ECNU CLI documentation and a local selftest command.
- Add ChatEnv provider metadata and `ECNUConfig` for `~/.chatarch/envs/ECNU/.env`.

### Changed

- Prepare `0.1.1` release to verify PyPI Trusted Publishing without repository-level PyPI token secrets.
- Change publish workflow to explicit `v*` tag / `workflow_dispatch` triggers with PyPI Trusted Publishing (`id-token: write` + `environment: pypi`).
- Load ECNU CLI defaults from chatenv and move default ECNU session/cache paths under `~/.chatarch/cache/chatnet/`.
