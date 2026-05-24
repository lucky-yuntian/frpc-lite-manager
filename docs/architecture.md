# 代码架构

## 技术栈

- Python 3.11+：使用标准库 `tomllib` 解析 TOML。
- Flask 3.0.3：提供 Web 页面和 JSON API。
- 原生 HTML/CSS/JavaScript：前端模板直接内嵌在 `app.py` 的 `HTML` 字符串中。
- systemd：通过 `systemctl` 管理 `frpc.service`。
- journalctl：读取 FRPC 最近日志。

## 文件结构

```text
.
├── app.py
├── requirements.txt
├── README.md
├── deploy
│   ├── frpc-lite-manager.service
│   └── install.sh
└── docs
    ├── README.md
    ├── api-reference.md
    ├── architecture.md
    ├── data-model.md
    ├── development-guide.md
    └── project-background.md
```

## 入口与全局配置

`app.py` 顶部定义了应用和关键常量：

```python
APP = Flask(__name__)
CONFIG_PATH = Path('/opt/frp/frpc.toml')
STATE_PATH = Path('/opt/frp/frpc-lite-manager.json')
SERVICE_NAME = 'frpc.service'
```

这些常量决定了管理器的运行环境。后续如果要增强可部署性，建议优先改成从环境变量读取，并保留当前值作为默认值。

## 后端模块划分

虽然当前代码都在 `app.py` 中，但逻辑上可以分为几层：

- Web 页面层：`index()` 返回内嵌的 `HTML`。
- API 层：`/api/config`、`/api/build-toml`、`/api/validate`、`/api/restart`、`/api/status`、`/api/logs`。
- 数据转换层：`normalize_rule()`、`parse_config_text()`、`build_toml()`。
- 持久化层：`load_state()`、`save_state()`。
- 运行环境层：`run_cmd()`、`check_tcp()`。

## 前端模块划分

前端 JavaScript 同样内嵌在 `HTML` 字符串中，主要职责如下：

- 规则状态：`proxies` 保存当前页面规则列表。
- 视图控制：`viewMode` 在卡片视图和表格视图间切换，并写入 `localStorage`。
- 数据规范化：`normalizeProxy()` 给规则补齐默认值和前端 `_id`。
- 表单收集：`collectConfig()` 生成后端 API 需要的 `server` 和 `proxies`。
- 渲染规则：`renderRules()`、`renderCards()`、`renderTable()`。
- 后端交互：`loadConfig()`、`saveConfig()`、`previewToml()`、`runValidation()`、`restartService()`、`loadStatus()`、`loadLogs()`。

## 主要数据流

```mermaid
flowchart TD
  A["浏览器打开 /"] --> B["Flask 返回内嵌 HTML"]
  B --> C["前端调用 GET /api/config"]
  C --> D{"状态 JSON 存在?"}
  D -- "是" --> E["读取 frpc-lite-manager.json"]
  D -- "否" --> F["解析 frpc.toml"]
  E --> G["渲染服务配置和规则"]
  F --> G
  G --> H["用户编辑并保存"]
  H --> I["POST /api/validate"]
  I --> J{"校验通过?"}
  J -- "否" --> K["返回错误并阻止保存"]
  J -- "是" --> L["POST /api/config"]
  L --> M["写入 frpc.toml"]
  L --> N["写入 frpc-lite-manager.json"]
  H --> O["POST /api/restart"]
  O --> P["systemctl restart frpc.service"]
```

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
5. `templates/index.html` 和 `static/`：前端资源从 Python 字符串中移出。
6. `tests/`：围绕数据模型、TOML 生成和 API 行为补测试。

