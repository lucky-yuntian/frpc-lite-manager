# 数据模型

## 管理状态文件

管理状态保存在：

```text
/opt/frp/frpc-lite-manager.json
```

它是管理页的完整数据源，结构如下：

```json
{
  "server": {
    "serverAddr": "frps.example.com",
    "serverPort": 7000,
    "token": "secret-token",
    "tlsEnable": true
  },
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
      "tags": ["ssh", "important"]
    }
  ]
}
```

`frpc-lite-manager.json` 会保存所有规则，包括禁用规则。

## 生效 TOML 文件

FRPC 实际读取：

```text
/opt/frp/frpc.toml
```

该文件由 `build_toml()` 生成，只包含启用规则：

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

## Server 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `serverAddr` | string | FRPS 服务端地址。 |
| `serverPort` | number | FRPS 服务端端口。 |
| `token` | string | token 认证密钥。 |
| `tlsEnable` | boolean | 是否启用 TLS。 |

## Proxy 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string | 规则名称，保存前要求非空且唯一。 |
| `type` | string | 当前支持 `tcp`、`http`、`https`。 |
| `localIP` | string | 本地服务地址，默认 `127.0.0.1`。 |
| `localPort` | number | 本地服务端口，启用规则要求填写。 |
| `remotePort` | number | TCP 规则的远端端口。 |
| `customDomains` | string[] | HTTP/HTTPS 规则的域名列表。 |
| `enabled` | boolean | 是否写入 `frpc.toml`。 |
| `group` | string | 管理页分组，不写入 `frpc.toml`。 |
| `tags` | string[] | 管理页标签，不写入 `frpc.toml`。 |

前端额外使用 `_id` 和 `selected` 字段作为页面状态，导出和保存时不会依赖它们。

## 规范化规则

后端 `normalize_rule()` 会对规则做默认值补齐：

- `type` 缺省为 `tcp`。
- `localIP` 缺省为 `127.0.0.1`。
- `enabled` 缺省为 `true`。
- `customDomains` 和 `tags` 缺省为空数组。
- 字符串字段会做基本 `strip()`。

## 兼容读取

如果 `/opt/frp/frpc-lite-manager.json` 不存在，`load_state()` 会回退读取 `/opt/frp/frpc.toml`，并通过 `parse_config_text()` 转换成页面状态。

当前 TOML 解析支持两种写法：

```toml
auth.token = "secret"
transport.tls.enable = true
```

以及：

```toml
[auth]
token = "secret"

[transport.tls]
enable = true
```

## 保存注意事项

保存时会重新生成整个 `frpc.toml`。当前实现不会保留原 TOML 中的：

- 注释。
- 字段顺序。
- 未被代码识别的配置项。
- 额外高级配置段。

如果后续需要保留高级配置，建议增加“原始 TOML 扩展区”或切换到支持写回的 TOML 库，并设计清晰的字段保留策略。

