# TP-Link WAN 查询与映射更新验收

使用默认配置中已授权的测试路由器。准备一条专用测试规则，用 `NAME`、`OLD_SPEC`、`OLD_PROTO` 记录其名称、原规格和协议。把 `NEW_SPEC` 设为同一测试主机上不冲突的另一条规格，格式为 `外部端口:目标IPv4:内部端口`。线上设备只做查询和预览。

## 1. 查询上级网络地址

1. 对照管理页 WAN 状态，确认默认输出只有 WAN IPv4。
2. 解析 JSON，核对 `ipaddr` 与默认输出一致，且仅有允许的状态字段。两种输出都不含凭据和会话标识。

```sh
chatnet tplogin wan -I
chatnet tplogin wan --json -I
```

## 2. 预览与重复执行

1. 查看规则，按名称预览新规格。输出包含目标名称、旧规格、新规格和保留的原协议。
2. 复查所有规则，结果与开始时一致。仅在隔离测试设备上重复原规格，确认提示无需变更。

```sh
chatnet tplogin ufw status
chatnet tplogin ufw update "$NEW_SPEC" --name "$NAME" --dry-run -I
chatnet tplogin ufw status
```

## 3. 仅在隔离测试设备上更新和恢复

1. 预先登记恢复操作。按名称更新规格和协议，核对命令成功且回读与预期一致，其他规则保持原样。
2. 即使检查失败，也用原规格和原协议恢复该条规则，再对照原始规则表。

```sh
set -eu
restore_rule() {
  chatnet tplogin ufw update "$OLD_SPEC" --name "$NAME" --proto "$OLD_PROTO" -I
  chatnet tplogin ufw status
}
trap restore_rule EXIT
chatnet tplogin ufw update "$OLD_SPEC" --name "$NAME" -I
chatnet tplogin ufw update "$NEW_SPEC" --name "$NAME" --proto tcp -I
chatnet tplogin ufw status
```

## 4. 迁移后核对原有命令

1. 检查 `info` 和不带子命令的 `ufw` 能分别读取设备信息和现有规则。`ufw status` 应给出相同规则。
2. 在私有临时目录导出规则，核对规格、协议和旧版 JSON 格式。添加、删除及导入操作由离线测试覆盖。

```sh
chatnet tplogin info
chatnet tplogin ufw
chatnet tplogin ufw status
chatnet tplogin ufw dump "$TEST_DIR/rules.json"
```
