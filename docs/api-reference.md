# API 参考

所有接口都由 `app.py` 中的 Flask 应用提供，默认监听：

```text
http://127.0.0.1:9080
```

## GET /

返回管理页面 HTML。

## GET /api/config

读取当前管理配置。

响应示例：

```json
{
  "server": {
    "serverAddr": "frps.example.com",
    "serverPort": 7000,
    "token": "secret-token",
    "tlsEnable": true
  },
  "proxies": [],
  "toml": "serverAddr = \"frps.example.com\"\n"
}
```

读取逻辑：

1. 优先读取 `/opt/frp/frpc-lite-manager.json`。
2. 如果状态文件不存在，则读取并解析 `/opt/frp/frpc.toml`。
3. 同时返回磁盘上的原始 TOML 文本给右侧“当前 TOML”区域展示。

## POST /api/build-toml

根据请求体生成 TOML 预览，不写入磁盘。

请求体：

```json
{
  "server": {
    "serverAddr": "frps.example.com",
    "serverPort": 7000,
    "token": "secret-token",
    "tlsEnable": true
  },
  "proxies": []
}
```

成功响应：

```json
{
  "ok": true,
  "toml": "serverAddr = \"frps.example.com\"\nserverPort = 7000\n"
}
```

失败响应状态码为 `400`：

```json
{
  "ok": false,
  "message": "生成失败：..."
}
```

## POST /api/validate

校验服务端配置和规则，并检查本地端口可达性。

成功或失败都返回 `200`，通过 `ok` 表示是否存在错误：

```json
{
  "ok": false,
  "errors": ["FRPS 服务端地址不能为空"],
  "warnings": [],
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

- `serverAddr`、`serverPort`、`token` 必填。
- 规则名必填且不能重复。
- 协议必须是 `tcp`、`http`、`https`。
- `localIP` 必填。
- 启用规则必须填写 `localPort`。
- TCP 启用规则必须填写 `remotePort`。
- HTTP/HTTPS 启用规则必须至少填写一个 `customDomains`。
- 如果填写了 `localIP` 和 `localPort`，会尝试 TCP 连接并生成提醒。

## POST /api/config

保存配置到磁盘。

请求体同 `/api/build-toml`。

执行流程：

1. 调用 `validate_payload()`。
2. 如果存在错误，返回 `400`，不写磁盘。
3. 调用 `build_toml()` 生成只包含启用规则的 TOML。
4. 写入 `/opt/frp/frpc.toml`。
5. 写入 `/opt/frp/frpc-lite-manager.json`。

成功响应：

```json
{
  "ok": true,
  "message": "配置已保存",
  "toml": "...",
  "errors": [],
  "warnings": [],
  "portChecks": []
}
```

失败响应：

- `400`：配置校验未通过。
- `500`：写文件或生成 TOML 时发生异常。

## POST /api/restart

重启 FRPC 服务。

实际执行：

```bash
systemctl restart frpc.service
```

成功响应：

```json
{
  "ok": true,
  "message": "frpc 已重启"
}
```

失败时返回 `500`，`message` 中包含 `systemctl` 输出。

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
  "checked_at": "2026-05-23 16:50:00"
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

