# 开发指南

## 本地运行

当前代码默认读写 `/opt/frp` 并调用 systemd，最贴近真实环境的开发方式是在 Linux 主机上运行：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

启动后访问：

```text
http://127.0.0.1:9080
```

在 Windows 或没有 systemd 的环境中，可以做静态代码检查和语法检查，但 `/api/status`、`/api/logs`、`/api/restart` 这类接口会因为缺少 `systemctl` 或 `journalctl` 而不可用。

## 部署

目标机器上执行：

```bash
chmod +x deploy/install.sh
sudo bash deploy/install.sh
```

默认部署到：

```text
/opt/frpc-lite-manager
```

管理页服务：

```text
frpc-lite-manager.service
```

受管 FRPC 服务：

```text
frpc.service
```

## 开发验证

当前仓库没有自动化测试。修改后至少建议执行：

```bash
python -m py_compile app.py
```

在 Linux 目标环境中还应验证：

```bash
systemctl status frpc-lite-manager.service
curl http://127.0.0.1:9080/api/config
curl http://127.0.0.1:9080/api/status
```

涉及配置写入时，建议手动覆盖以下场景：

- 新增两个服务端并保存，确认生成两个独立的 `frpc.toml`。
- 为规则指定不同服务端，确认每份 TOML 只包含对应规则。
- 为规则选择“全部服务器”，确认规则写入每份 TOML。
- 删除仍有规则引用的服务端时，确认被阻止。
- 重命名服务端后保存，确认配置文件路径不变。
- 新增 TCP 规则并保存。
- 新增 HTTP/HTTPS 规则并保存。
- 禁用规则后确认它仍保存在 JSON，但不写入对应服务端的 `frpc.toml`。
- 重复规则名时确认无法保存。
- 同一服务端重复远程端口时确认无法保存，不同服务端重复端口时允许保存。
- 本地端口不可达时确认只产生 warning，不阻止保存。
- 保存并重启后确认受管 FRPC 状态正常。

## 推荐改造顺序

### 1. 配置外置

把硬编码路径和服务名改为环境变量：

- `FRPC_CONFIG_PATH`
- `FRPC_MANAGER_STATE_PATH`
- `FRPC_SERVICE_NAME`
- `FRPC_MANAGER_HOST`
- `FRPC_MANAGER_PORT`

这样能降低本地开发和多环境部署成本。

### 2. 增加基础认证

当前服务适合只在可信内网访问。若需要跨网段或公网访问，应先增加：

- 登录认证或反向代理鉴权。
- CSRF 防护。
- 明确的监听地址策略。
- 操作日志。

### 3. 拆分单文件

当功能继续增长时，将 `app.py` 拆成后端模块、模板和静态资源，降低维护成本。

建议结构：

```text
frpc_lite_manager/
├── __init__.py
├── config.py
├── models.py
├── frpc_config.py
├── service.py
├── routes.py
├── templates/
└── static/
```

### 4. 补测试

优先覆盖纯函数：

- `normalize_rule()`
- `parse_config_text()`
- `build_toml()`
- `validate_payload()`

随后再用 Flask test client 覆盖 API。

### 5. TOML 保留策略

如果要支持更多 FRPC 高级配置，需要明确保存策略：

- 管理页是否完全接管 `frpc.toml`。
- 未识别字段是否保留。
- 注释是否保留。
- 是否支持手写扩展块。

在策略明确前，不建议直接扩大字符串拼接范围。

## 当前代码注意点

- `validate_payload()` 会对填写了合法本地端口的规则做 TCP 连接检测，包括已禁用规则；不可达只作为 warning。
- `build_toml()` 假设输入已经通过校验，直接把端口转换为 `int`。
- `run_cmd()` 带有 12 秒超时，命令卡住时会返回 `124`。
- 前端页面在 `templates/index.html`，脚本仍是单文件内嵌，后续 UI 改动前建议先拆分静态文件。
- `app.py` 里还保留一段历史内嵌 `HTML` 字符串，但实际路由不使用它。
- 服务端配置文件路径由后端分配和保存，客户端提交的 `configPath` 不会用于任意写文件。
- “保存并重启”目前只重启受管的主 FRPC 服务/进程，其他服务端配置需要对应实例加载。
- 管理页服务以 root 运行，权限足够但风险也更高。

## 可扩展功能池

- 分组折叠显示。
- 分组批量启用和禁用。
- 保存前 diff 对比。
- 配置版本历史和回滚。
- 多 FRPS 环境切换。
- 更完整的 FRPC 字段支持。
- 登录认证和操作审计。
- systemd 命令超时和错误分类。

