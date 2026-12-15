# TP-Link WAN 与映射更新离线测试

用 Click 的 `CliRunner` 调用真实命令和 `TPLogin`，提供虚构配置，在 `_ds_request` 处记录并模拟设备请求。禁止访问网络或使用真实凭据。每例使用独立的 WAN 状态和两条映射。

## 1. WAN 输出与错误

1. 模拟读取 `network.wan_status`。检查默认输出只有 IPv4，JSON 只包含 `ipaddr`、`netmask`、`gateway`、`proto`、`link_status`、`pri_dns`、`snd_dns`、`up_time`、`phy_status` 中已有字段。附加的敏感字段不能出现在输出中。
2. 同时核对公开的 `TPLogin.get_wan_status()` 返回相同的白名单字段。模拟读取失败和无有效地址，命令应非零退出。

```sh
python -m pytest -q tests/mock-cli-tests/tplogin/test_chatnet_tplogin_update.py -k wan
```

## 2. 按名称更新、预览与跳过

1. 先读 `firewall.redirect`，按名称选中指定规则。省略协议时保留原协议，显式指定时允许变更。覆盖单端口和端口段。
2. 检查只向 `firewall.<规则名>` 发送一次增量 `set`，再读规则验证。确保未指定的设备字段和其他规则保持原样，输出包含名称、前后规格和协议。
3. 预览和重复提交相同配置均返回成功且不写入。

```sh
python -m pytest -q tests/mock-cli-tests/tplogin/test_chatnet_tplogin_update.py -k update
```

## 3. 缺参、校验与设备故障

1. 验证交互补参、密码输入遮蔽及 `-I` 缺参报错。非法规格、无匹配名称、冲突端口和读取失败都应非零退出且不写入。
2. 模拟写入失败、回读失败或回读内容不符，命令应非零退出，不能误报成功或尝试删除重建。

```sh
python -m pytest -q tests/mock-cli-tests/tplogin/test_chatnet_tplogin_update.py -k failure
```

## 4. 兼容原有命令及备份

1. 核对 `info` 读取设备型号，`ufw` 和 `ufw status` 都列出当前规则。
2. 添加一条独立规则，导出到测试临时目录。检查 JSON 包含原有映射规格和协议，且不含密码或会话标识。
3. 按名称删除新增规则，从旧版 `chattool.tplogin.ufw.v1` 备份合并恢复。确认仅恢复缺失规则，再次导入不产生重复写入。
4. 使用空备份或存在端口冲突的备份测试替换模式，确认先校验完整计划，失败时没有删除或新增请求。

```sh
python -m pytest -q tests/mock-cli-tests/tplogin/test_chatnet_tplogin_update.py -k legacy
```
