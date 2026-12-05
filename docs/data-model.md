# 数据模型

## 管理状态文件

管理状态保存在：

```text
/opt/frp/frpc-lite-manager.json
```

它是管理页的完整数据源，包含所有服务端连接和所有规则：

```json
{
  "servers": [
    {
      "id": "srv-hk",
      "name": "香港节点",
      "serverAddr": "frps.example.com",
      "serverPort": 7000,
      "token": "secret-token",
      "tlsEnable": true,
      "configPath": "/opt/frp/frpc.toml"
    },
    {
      "id": "srv-backup",
      "name": "备用节点",
      "serverAddr": "frps2.example.com",
      "serverPort": 7001,
      "token": "backup-token",
      "tlsEnable": false,
      "configPath": "/opt/frp/frpc-backup.toml"
    }
  ],
  "proxies": [
    {
      "name": "ssh",
      "type": "tcp",
      "localIP": "127.0.0.1",
      "localPort": 22,
      "remotePort": 60022,
      "customDomains": [],
      "enabled": true,
      "group": "infra",
      "tags": ["ssh", "important"],
      "serverId": "srv-hk"
    },
    {
      "name": "web",
      "type": "http",
      "localIP": "127.0.0.1",
      "localPort": 3000,
      "remotePort": "",
      "customDomains": ["app.example.com"],
      "enabled": true,
      "group": "web",
      "tags": [],
      "serverId": "all"
    }
  ],
  "settings": {
    "portLimit": 30
  }
}
```

`serverId` 支持两种值：

- `all`：规则写入所有服务端的 `frpc.toml`。
- 具体服务端 ID：规则只写入该服务端的 `frpc.toml`。

## Server 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 服务端唯一 ID，由前端或后端生成。 |
| `name` | string | 服务端名称，要求唯一且不能为“全部服务器”。 |
| `serverAddr` | string | FRPS 服务端地址。 |
| `serverPort` | number | FRPS 服务端端口，1-65535。 |
| `token` | string | token 认证密钥。 |
| `tlsEnable` | boolean | 是否启用 TLS。 |
| `configPath` | string | 该服务端独享的 `frpc.toml` 路径，由后端分配。 |

`GET /api/config` 还会返回一些不影响持久化的派生字段：

- `configExists`：配置文件是否已生成。
- `configUpdatedAt`：配置文件最后修改时间。
- `ruleCount` / `enabledRuleCount`：分配给该服务端的规则数量。
- `allRuleCount`：其中来自“全部服务器”的规则数量。
- `serviceName` / `serviceActive`：该服务端对应的 systemd 单元及其运行状态（仅 Linux/systemd 模式）。

## Proxy 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string | 规则名称，保存前要求非空且唯一。 |
| `type` | string | 当前支持 `tcp`、`udp`、`http`、`https`。 |
| `localIP` | string | 本地服务地址，默认 `127.0.0.1`。 |
| `localPort` | number | 本地服务端口，启用规则要求填写。 |
| `remotePort` | number | TCP/UDP 规则的远端端口。 |
| `customDomains` | string[] | HTTP/HTTPS 规则的域名列表。 |
| `enabled` | boolean | 是否写入服务端的 `frpc.toml`。 |
| `group` | string | 管理页分组，不写入 `frpc.toml`。 |
| `tags` | string[] | 管理页标签，不写入 `frpc.toml`。 |
| `serverId` | string | `all` 或某个服务端 ID。 |

## 配置文件路径规则

- 第一个服务端默认使用 `FRPC_CONFIG_PATH`（`/opt/frp/frpc.toml` 或 `.local/frpc.toml`）。
- 其他服务端默认生成在同目录，文件名形如 `frpc-<name-slug>.toml`。
- 名称没有 ASCII 字母或数字时，使用服务端 ID，例如 `frpc-srv-a1b2c3d4.toml`。
- 路径会保存在管理状态中；重命名服务端不会改变已有路径。
- 后端只从已保存状态中恢复路径，不接受客户端任意指定写入路径。

## 生效 TOML 文件

每个服务端读取自己的 TOML，只包含分配给它的启用规则。例如“香港节点”：

```toml
serverAddr = "frps.example.com"
serverPort = 7000
auth.method = "token"
auth.token = "secret-token"
transport.tls.enable = true

[[proxies]]
name = "ssh"
type = "tcp"
localIP = "127.0.0.1"
localPort = 22
remotePort = 60022
```

“全部服务器”规则会同时出现在每个服务端的 TOML 中。

## 多实例运行（Linux/systemd）

管理状态中的服务端与运行实例对应关系：

| 服务端 | systemd 单元 | 配置文件 |
| --- | --- | --- |
| 主服务端（`configPath` 等于 `FRPC_CONFIG_PATH`） | `frpc.service` | `/opt/frp/frpc.toml` |
| 次要服务端 | `frpc-server@<instance>.service` | `/opt/frp/frpc-<instance>.toml` |

管理器会自动创建并维护以下模板单元：

- `frpc-server@.service`：按实例运行 `/opt/frp/frpc -c /opt/frp/frpc-<instance>.toml`。
- `frpc-server@.path`：监听对应 TOML 变化。
- `frpc-server-reload@.service`：配置变化时重启对应实例。

保存配置时，管理器会：

- 确保模板单元存在并执行 `systemctl daemon-reload`。
- `enable --now` 每个次要服务端的 service 和 path 单元。
- 对已删除的服务端执行 `disable --now`，停止并禁用其实例。
- 保持主服务端 `frpc.service` 不变。

删除或重命名服务端不会自动删除已经生成的配置文件。

## 校验规则

保存前由后端 `validate_payload()` 校验：

- 名称重复、端口越界、服务端字段缺失会阻止保存。
- 每个服务端的配置文件路径必须唯一。
- 规则引用的服务端必须存在，或为 `all`。
- TCP/UDP 远程端口只需要在同一个服务端的有效规则集合内唯一；不同服务端可以复用同一远程端口。
- 端口冲突检查只针对启用规则。
- 本地端口可达性检查只产生 warning，不阻止保存。
- 管理状态中没有任何服务端但仍有规则时，保存会被阻止。

## 兼容读取

如果状态文件没有 `servers` 字段，`load_state()` 会把旧的 `server` 字段迁移成名为“默认服务端”的服务端（ID `srv-default`），并把旧规则全部分配给它。

如果状态文件不存在，则读取并解析主 `frpc.toml`，生成同样的默认服务端和规则列表。

保存时会写入新的 `servers` + `proxies` 结构；旧的 `server` 字段不再写入状态文件，但 API 响应里仍保留一份主服务端字段供兼容读取。

## 保存注意事项

保存时会重新生成每个服务端的整个 `frpc.toml`，不会保留原 TOML 中的：

- 注释。
- 字段顺序。
- 未被代码识别的配置项。
- 额外高级配置段。

如果需要保留高级配置，建议增加“原始 TOML 扩展区”或切换到支持写回的 TOML 库。
