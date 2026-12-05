# 代码架构

## 技术栈

- Python 3.11+：使用标准库 `tomllib` 解析 TOML。
- Flask 3.0.3：提供 Web 页面和 JSON API。
- 原生 HTML/CSS/JavaScript：页面位于 `templates/index.html`，通过 Flask `render_template()` 返回。
- systemd：通过 `systemctl` 管理 `frpc.service`。
- journalctl：读取 FRPC 最近日志。

## 文件结构

```text
.
├── app.py                         # Flask 应用、数据模型、API、服务控制
├── requirements.txt
├── README.md
├── templates
│   └── index.html                 # 单页管理界面（HTML/CSS/JS）
├── static                         # 图标等静态资源
├── deploy
│   ├── frpc-lite-manager.service
│   └── install.sh
├── desktop
│   └── FrpcServiceConsole         # Windows 服务控制台
└── docs
    ├── README.md
    ├── api-reference.md
    ├── architecture.md
    ├── data-model.md
    ├── development-guide.md
    └── project-background.md
```

`app.py` 中仍保留一段历史内嵌 `HTML` 字符串，但当前 `/` 路由实际使用 `templates/index.html`。

## 入口与全局配置

`app.py` 顶部定义了应用和关键常量：

```python
APP = Flask(__name__)
CONFIG_PATH = Path('/opt/frp/frpc.toml')
STATE_PATH = Path('/opt/frp/frpc-lite-manager.json')
SERVICE_NAME = 'frpc.service'
SERVER_ALL = 'all'
```

这些常量可以通过环境变量覆盖，具体见 README 的环境变量章节。

## 后端模块划分

- Web 页面层：`index()` 返回 `templates/index.html`。
- API 层：`/api/config`、`/api/build-toml`、`/api/validate`、`/api/server-test`、`/api/restart`、`/api/status`、`/api/logs`。
- 数据转换层：
  - `normalize_rule()`：规则默认值和服务端分配。
  - `normalize_server()`：服务端字段规范化。
  - `parse_config_text()`：从旧 TOML 读取服务端和规则。
  - `build_toml()`：生成单个服务端的 TOML。
  - `build_server_tomls()`：按 `serverId` 将规则分发到各服务端。
- 持久化层：
  - `load_state()`：读取状态文件；兼容旧结构；从主 TOML 迁移。
  - `save_state()`：写入 `servers` + `proxies` + `settings`。
  - `resolve_server_config_paths()`：按服务端 ID 恢复路径，或分配新的独立文件。
  - `decorate_servers()`：附加规则数量、配置文件状态等展示字段。
- 运行环境层：`run_cmd()`、`check_tcp()`、systemd / Windows 服务 / 本地进程控制。
- 多实例运行层：
  - `ensure_server_services()`：为次要服务端启用/停用 `frpc-server@<instance>.service` 和 path 单元。
  - `ensure_secondary_unit_templates()`：自动写入 systemd 模板单元。
  - `attach_server_service_status()`：为服务端列表附加运行状态。

## 前端模块划分

前端 JavaScript 位于 `templates/index.html` 末尾，主要职责如下：

- 状态：
  - `servers`：服务端连接列表。
  - `proxies`：规则列表，每条规则带 `serverId`。
  - `serverTests`：服务端连接测试结果。
  - `dirty` / `lastSavedSnapshot`：未保存状态和变更对比。
- 视图控制：`showView()`、`selectNav()` 在仪表盘、服务端连接、代理规则、日志等视图间切换。
- 服务端连接：`renderServers()`、`addServer()`、`editServer()`、`deleteServer()`、`testServer()`。
- 规则管理：`renderRules()`、`editRule()`、`saveRuleFromEditor()`、批量启停/复制/删除。
- 表单收集：`collectConfig()` 生成后端 API 需要的 `servers`、`proxies`、`settings`。
- 校验与保存：`runValidation()`、`saveConfig()`、`saveOnly()`、`restartService()`。
- 辅助视图：仪表盘统计、分组汇总、告警、右侧服务端摘要和运行状态。

## 主要数据流

```mermaid
flowchart TD
  A["浏览器打开 /"] --> B["Flask 返回 templates/index.html"]
  B --> C["前端调用 GET /api/config"]
  C --> D{"状态 JSON 存在?"}
  D -- "是" --> E["读取 servers + proxies；兼容旧 server 字段"]
  D -- "否" --> F["解析主 frpc.toml，生成默认服务端"]
  E --> G["渲染服务端连接和规则列表"]
  F --> G
  G --> H["用户编辑服务端 / 规则分配"]
  H --> I["POST /api/validate"]
  I --> J{"校验通过?"}
  J -- "否" --> K["返回错误并阻止保存"]
  J -- "是" --> L["POST /api/config"]
  L --> M["按 serverId 生成每个服务端的 TOML"]
  M --> N["写入各服务端 frpc.toml"]
  N --> O["写入管理状态 JSON"]
  H --> P["POST /api/restart"]
  P --> Q["重启受管 frpc 服务/进程"]
```

## 多服务端配置文件

- 主服务端使用 `FRPC_CONFIG_PATH`。
- 其他服务端在同目录生成 `frpc-<name-slug>.toml` 或 `frpc-<server-id>.toml`。
- 路径保存在状态文件中，重命名服务端不会改变路径。
- 规则的 `serverId` 为 `all` 时，规则进入每个服务端的 TOML；否则只进入指定服务端。

## 部署流程

`deploy/install.sh` 会：

1. 将仓库内容同步到 `/opt/frpc-lite-manager`。
2. 创建 Python 虚拟环境。
3. 安装 `requirements.txt`。
4. 安装 `deploy/frpc-lite-manager.service` 到 `/etc/systemd/system/`。
5. 执行 `systemctl daemon-reload`。
6. 启用并启动管理页服务。

管理页服务以 root 运行，因此能写 `/opt/frp` 并管理 `frpc.service`。这简化了部署，但也意味着必须谨慎处理鉴权和暴露范围。

## 适合后续拆分的方向

如果项目继续增长，可以按以下顺序拆分：

1. `config.py`：路径、服务名、端口等配置读取。
2. `models.py`：server 和 proxy 的数据结构与规范化。
3. `frpc_config.py`：TOML 解析、构建和校验。
4. `service.py`：systemd、journalctl、端口检测。
5. `templates/index.html` 和 `static/`：进一步拆分前端脚本。
6. `tests/`：围绕数据模型、TOML 生成和 API 行为补测试。

## 已知边界

- 当前重启操作面向受管主 frpc 服务/进程；其他服务端的配置文件已经生成，但需要由对应的 frpc 实例加载。
- 管理状态和配置文件通过普通文件读写，没有跨进程锁。
- 没有登录认证、CSRF 防护和审计日志，适合可信内网使用。
