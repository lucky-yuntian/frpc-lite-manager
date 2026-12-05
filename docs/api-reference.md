# API 参考

所有接口都由 `app.py` 中的 Flask 应用提供，默认监听：

```text
http://127.0.0.1:9080
```

## GET /

返回管理页面 HTML（`templates/index.html`）。

## GET /api/config

读取当前管理配置，包括所有服务端、规则、派生统计和主服务端 TOML 文本。

响应示例：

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
      "configPath": "/opt/frp/frpc.toml",
      "configExists": true,
      "configUpdatedAt": "2026-12-05 10:28:09",
      "ruleCount": 2,
      "enabledRuleCount": 2,
      "allRuleCount": 1,
      "serviceName": "frpc.service",
      "serviceActive": true
    }
  ],
  "server": {
    "serverAddr": "frps.example.com",
    "serverPort": 7000,
    "token": "secret-token",
    "tlsEnable": true
  },
  "proxies": [],
  "settings": {
    "portLimit": 30
  },
  "toml": "serverAddr = \"frps.example.com\"\n"
}
```

读取逻辑：

1. 优先读取管理状态文件；如果缺少 `servers` 字段，自动迁移旧的单服务端结构。
2. 如果状态文件不存在，则读取并解析主 `frpc.toml`。
3. `servers` 中的派生字段（规则数、配置文件状态、systemd 单元状态等）只用于展示，不写回状态文件。
4. `server` 和 `toml` 分别返回主服务端字段和主配置文件内容，用于兼容旧调用方。

## POST /api/build-toml

根据每个服务端的规则分配生成 TOML 预览，不写入磁盘。

请求体：

```json
{
  "servers": [
    {
      "id": "srv-hk",
      "name": "香港节点",
      "serverAddr": "frps.example.com",
      "serverPort": 7000,
      "token": "secret-token",
      "tlsEnable": true
    }
  ],
  "proxies": [
    {
      "name": "ssh",
      "type": "tcp",
      "localIP": "127.0.0.1",
      "localPort": 22,
      "remotePort": 60022,
      "enabled": true,
      "serverId": "srv-hk"
    }
  ]
}
```

成功响应：

```json
{
  "ok": true,
  "servers": [
    {
      "id": "srv-hk",
      "name": "香港节点",
      "configPath": "/opt/frp/frpc.toml",
      "toml": "serverAddr = \"frps.example.com\"\n..."
    }
  ],
  "tomls": {
    "srv-hk": "serverAddr = \"frps.example.com\"\n..."
  },
  "toml": "serverAddr = \"frps.example.com\"\n..."
}
```

失败响应状态码为 `400`：

```json
{
  "ok": false,
  "message": "生成失败：..."
}
```

如果请求体只有旧版 `server` 字段，会按单服务端兼容处理。

## POST /api/validate

校验服务端配置和规则，并检查本地端口可达性。

请求体与保存接口相同。成功或失败都返回 `200`，通过 `ok` 表示是否存在错误：

```json
{
  "ok": false,
  "errors": ["[服务端 香港节点] 服务端地址不能为空"],
  "warnings": ["[ssh] 本地端口 127.0.0.1:22 当前不可达"],
  "portChecks": [
    {
      "name": "ssh",
      "host": "127.0.0.1",
      "port": 22,
      "reachable": true
    }
  ]
}
```

校验规则：

- 服务端名称必填、唯一且不能是“全部服务器”。
- 服务端地址、端口、Token 必填，端口范围 1-65535。
- 至少存在一个服务端（没有规则时只产生提醒）。
- 规则名必填且不能重复。
- 协议必须是 `tcp`、`udp`、`http`、`https`。
- `localIP` 必填。
- 启用规则必须填写 `localPort`；端口必须是 1-65535。
- TCP/UDP 启用规则必须填写 `remotePort`。
- HTTP/HTTPS 启用规则必须至少填写一个 `customDomains`。
- 规则的 `serverId` 必须存在，或为 `all`。
- 同一服务端的远程端口不能冲突；不同服务端可以复用相同端口。
- 如果填写了 `localIP` 和合法的 `localPort`，会尝试 TCP 连接并生成提醒。

## POST /api/config

保存配置到磁盘。

请求体与 `/api/build-toml` 相同，另可包含 `settings`：

```json
{
  "servers": [],
  "proxies": [],
  "settings": {
    "portLimit": 30
  }
}
```

执行流程：

1. 规范化服务端和规则，并从已保存状态恢复/分配每个服务端的配置文件路径。
2. 调用 `validate_payload()`；存在错误时返回 `400`，不写磁盘。
3. 计算每个服务端的 TOML，只包含分配给它的启用规则。
4. 分别写入每个服务端的 `configPath`。
5. 写入管理状态文件（`servers` + `proxies` + `settings`）。

成功响应会返回写入后的服务端列表、规则、设置、多实例操作结果和主服务端 TOML：

```json
{
  "ok": true,
  "message": "配置已保存，已写入 2 个服务端配置文件",
  "servers": [],
  "server": {},
  "proxies": [],
  "settings": {"portLimit": 30},
  "services": {
    "ok": true,
    "skipped": false,
    "errors": [],
    "messages": ["frpc-server@backup.service 已启用"]
  },
  "toml": "...",
  "errors": [],
  "warnings": [],
  "portChecks": []
}
```

在 Linux/systemd 部署下，保存配置还会自动启动次级服务端实例，并停用已删除服务端对应的实例。

失败响应：

- `400`：配置校验未通过，`message` 为第一条错误。
- `500`：写文件或生成 TOML 时发生异常。

## POST /api/server-test

测试某个服务端地址和端口的 TCP 可达性，用于“服务端连接”页面的“测试连接”按钮。

请求体：

```json
{
  "server": {
    "serverAddr": "frps.example.com",
    "serverPort": 7000
  }
}
```

响应：

```json
{
  "ok": true,
  "reachable": true,
  "latencyMs": 23,
  "message": "服务端地址可达（frps.example.com:7000）"
}
```

不可达时 `reachable` 为 `false`，`latencyMs` 为 `null`。端口或地址无效时返回 `400`。

## POST /api/restart

重启 FRPC 服务。

实际执行逻辑与运行环境有关：

- Windows 服务：重启配置的 Windows 服务。
- Windows 本地进程：重启本地 `frpc.exe`（使用主服务端配置文件）。
- Linux systemd：重启 `frpc.service`，并确保每个次要服务端的 `frpc-server@<instance>.service` / `.path` 已启用。
- Linux 本地进程：重启本地 `frpc` 进程（使用主服务端配置文件）。
- 没有可重启目标时：按现有逻辑重启管理服务或返回明确原因。

systemd 模式下，次要实例的配置变化由 path 单元监听，保存配置即会自动重启对应实例。

成功响应示例：

```json
{
  "ok": true,
  "message": "frpc 已重启"
}
```

失败时返回 `500`，`message` 中包含底层命令输出。

## GET /api/status

读取 FRPC 服务状态。

实际执行：

```bash
systemctl is-active frpc.service
systemctl is-enabled frpc.service
systemctl status frpc.service --no-pager --full
```

响应示例：

```json
{
  "active": true,
  "enabled": true,
  "summary": "Active: active (running) ...",
  "checked_at": "2026-12-05 10:30:00"
}
```

## GET /api/logs

读取 FRPC 最近日志。

实际执行：

```bash
journalctl -u frpc.service --no-pager -n 120
```

响应示例：

```json
{
  "logs": "..."
}
```
