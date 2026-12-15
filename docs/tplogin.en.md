# TP-Link routers

Use `chatnet tplogin` to read the router’s WAN address, inspect virtual servers or update a port forwarding rule. First check that you can reach the management page of a router you administer and that its firmware supports the TP-Link management interface. The `ufw` group operates on the router’s port forwarding table.

## Moving from ChatTool

| Earlier entry point | ChatNet 0.2.7 |
| --- | --- |
| `chattool tplogin info` | `chatnet tplogin info` |
| `chattool tplogin ufw …` | `chatnet tplogin ufw …` with the same subcommands and arguments |
| `from chattool.tools import TPLogin` | `from chatnet import TPLogin` |

If the same environment also contains ChatTool, upgrade it to 7.1.7 or later to avoid duplicate TPLink registration. Check that `chatenv status` lists `chatnet` as the TPLink provider.

Use `chatnet --version` and `chatnet tplogin --help` to check that your installation includes this command group. ChatNet reuses the ChatEnv `TPLink` provider and its `tplink` and `tplogin` aliases. Keep your existing settings. For first-time setup, run this command in the Python environment where you installed ChatNet and follow the prompts.

```sh
chatenv init -t tplink -i
```

| Field | Value |
| --- | --- |
| `TPLOGIN_URL` | Router management URL, defaulting to `http://192.168.1.1` |
| `TPLOGIN_AUTH_PASSWORD` | Router administrator password. It may differ from the Wi-Fi passphrase. Use the sensitive field prompt and keep the password out of shell arguments and scripts |

Use `chatenv test -t tplink` to check the URL format and password configuration locally. Run the queries below to check actual login and device communication.

## Check the device and WAN address

```sh
chatnet tplogin info
chatnet tplogin wan -I
chatnet tplogin wan --json -I
chatnet tplogin ufw status
```

Use `info` to verify the device. By default `wan` prints only the WAN IPv4 address so scripts can read it directly. Failed login, failed reads and missing or invalid IPv4 addresses produce a nonzero exit status. If the administrator password is missing, use `chatnet tplogin wan -i` for a hidden terminal prompt. Use `-I` in scripts to disable prompting.

The WAN IPv4 address belongs to the router on the upstream network and may be private. To verify a mapping, connect to this address and the external port from the intended upstream network.

`--json` includes only the following fields when the router supplies them.

| Fields | Meaning |
| --- | --- |
| `ipaddr`, `netmask`, `gateway` | WAN IPv4, subnet mask and upstream gateway |
| `pri_dns`, `snd_dns` | Primary and secondary DNS |
| `proto`, `link_status`, `phy_status`, `up_time` | Connection type, link status, physical state and uptime |

`chatnet tplogin ufw` also lists the rules, and existing scripts can keep using `ufw list`. Check the `NAME`, protocol, external port, destination and internal port. The `ID` is the current row number. Refresh the listing after a change.

## Update one rule by name

Write `RULE_SPEC` as `EXTERNAL_PORT:DESTINATION_IPV4:INTERNAL_PORT`. The external port accepts a single value such as `8443:192.0.2.30:443` or a range such as `8000-8005:192.0.2.30:8000`. Replace the documentation address and sample rule name with your LAN destination and the name from the listing.

```sh
chatnet tplogin ufw update 8443:192.0.2.30:443 --name redirect_1 --dry-run -I
```

The preview reads live rules and shows the old and proposed specifications and protocols without writing. Omit `--proto` to preserve the current protocol, or select `tcp`, `udp` or `all`. Use `-i` for interactive input or `-I` to fail on missing input without prompting.

Once you have checked the preview, remove `--dry-run` to apply the change. Editing the mapping you use for remote access can interrupt the connection.

```sh
chatnet tplogin ufw update 8443:192.0.2.30:443 --name redirect_1 -I
chatnet tplogin ufw status
```

ChatNet sends one `set` request containing only changed fields on the named rule, then reads the rule back to verify it. The rule stays in place and other fields and rules remain intact. Matching settings skip the write. Check the listing if the name is missing or ports conflict. If verification fails after a write, inspect the current state before retrying because the change may already have taken effect.

## Add, delete and back up rules

Each example is a separate operation. New rules default to `--proto all`. Specify the protocol the service needs. For deletion, choose either the rule name or its current row number.

| Operation | Command |
| --- | --- |
| Add a TCP mapping | `chatnet tplogin ufw add 8443:192.0.2.30:443 --proto tcp` |
| Delete by name | `chatnet tplogin ufw delete --name redirect_1` |
| Delete by current row | `chatnet tplogin ufw delete --id 1` |
| Export rules | `chatnet tplogin ufw dump rules.json` |
| Merge a backup | `chatnet tplogin ufw load rules.json` |

Exports retain the `chattool.tplogin.ufw.v1` format with a `spec` and `proto` for each rule. Omitting the path writes `tplogin_ufw_rules.json` in the current directory. Keep the file private because it describes internal addresses and ports. You can load existing backups directly. The default `--merge` mode adds missing rules only.

For bulk imports, `--delete` removes rules absent from the file. `--replace` clears all rules before rebuilding from the file. These options are mutually exclusive and can interrupt services. Use `ufw update` for a single change. See the [Python API](api.md#tplogin) to preview the same change in code.
