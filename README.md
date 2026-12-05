# FRPC Lite Manager

轻量 FRPC 管理工具，包含一个 Web 管理页和一个 Windows 服务控制台，适合单机或小规模内网穿透场景。

项目会同时管理两类数据：

- 生效配置：每个服务端一份 `frpc.toml`
- 管理状态：`frpc-lite-manager.json` / `.local/state.json`

每个服务端使用独立的 `frpc.toml`，只写入分配给该服务端的已启用规则；管理状态文件保存完整数据，包括所有服务端、已禁用规则、分组、标签等信息。

## 当前功能

### Web 管理页

- 管理多个带名称的服务端连接，每个服务端生成独立的 `frpc.toml`
- 代理规则可选择转发到指定服务端，或选择“全部服务器”同步写入所有服务端
- 仪表盘展示总规则、启用数、TCP/UDP 规则数量和端口使用
- 新增、编辑、复制、删除代理规则
- 批量启用、禁用、删除、复制规则
- 按名称、协议、端口、域名、分组、服务端、标签筛选
- 右侧状态面板可折叠，折叠后使用右上侧边按钮恢复，不覆盖内容
- 右侧面板显示运行状态、服务端摘要、服务信息和变更对比（不再显示 TOML 预览）
- 查看运行状态、日志、告警、配置版本和系统设置
- 保存配置和保存并重启均使用真实后端接口，不做前端模拟
- 重启时显示带背景虚化和完成动画的状态弹窗

### 多服务端连接

“服务端连接”页面是服务端的配置区域，可新增、编辑、测试和删除连接：

- 每个服务端必须填写名称、地址、端口和 Token，名称用于规则分配和识别。
- 主服务端沿用 `FRPC_CONFIG_PATH`（默认 `/opt/frp/frpc.toml`）。
- 新增服务端的配置文件自动生成在主配置同目录，例如 `frpc-hk.toml`、`frpc-backup.toml`；无 ASCII 名称时使用服务端 ID。
- 已生成的配置文件路径会保存在管理状态中，重命名服务端不会改变路径。
- 删除服务端前需要先把引用它的规则改到其他服务端或“全部服务器”；已生成的配置文件不会被自动删除。

规则列表只在“代理规则”入口维护。规则编辑弹窗中的“服务端”下拉框决定该规则进入哪个 `frpc.toml`；选择“全部服务器”时，规则会写入每个服务端的配置文件。

Linux/systemd 部署下，管理器会自动托管次要服务端实例：

- 保存配置时，为每个次要服务端启用并启动 `frpc-server@<实例>.service`，同时启用 `frpc-server@<实例>.path` 配置监听。
- 配置文件被重写后，systemd path 单元会自动重启对应实例，使新规则立即生效。
- 删除服务端后，保存配置会自动停用并禁用对应实例。
- “服务端连接”卡片会显示每个实例的运行状态。
- 主服务端继续使用现有的 `frpc.service`（`FRPC_SERVICE_NAME`）。

Windows/本地进程模式不使用 systemd 实例管理，仍按原有单实例逻辑运行。

### 重启策略

后端会按当前运行环境选择可用重启方式：

- Windows 服务：优先重启 `FRPC_WINDOWS_SERVICE_NAME` 指定的服务
- 本地进程：通过 `FRPC_BIN_PATH` 启动或重启 `frpc.exe`
- 管理服务：由服务控制台启动时，可重启管理服务本身
- Linux systemd：在 Linux 环境中使用 `systemctl restart`

如果没有检测到可重启目标，接口会返回明确原因，不会假装重启成功。

### Windows 服务控制台

桌面控制台位于 `desktop/FrpcServiceConsole`，用于 Windows 场景下管理本项目：

- 查看 Web 管理服务运行状态
- 启动、关闭、重启服务
- 查看管理服务和 FRPC 进程日志
- 设置开机自启
- 设置静默启动
- 自定义 Web 服务端口
- 关闭窗口默认最小化到托盘
- 单实例运行，避免重复打开多个控制台窗口

## 默认行为

Linux/systemd 默认值：

- 主配置文件：`/opt/frp/frpc.toml`
- 其他服务端配置：`/opt/frp/frpc-<名称或ID>.toml`
- 状态文件：`/opt/frp/frpc-lite-manager.json`
- 受管服务：`frpc.service`
- 管理页端口：`9080`

Windows 本地开发默认值：

- 主配置文件：`.local/frpc.toml`
- 其他服务端配置：`.local/frpc-<名称或ID>.toml`
- 状态文件：`.local/state.json`
- FRPC 可执行文件：`.local/frpc.exe`
- 服务控制台默认端口：`5198`

## 环境变量

常用环境变量：

- `FRPC_CONFIG_PATH`：主服务端配置文件路径，其他服务端配置自动生成在同目录
- `FRPC_MANAGER_STATE_PATH`：管理状态文件路径
- `FRPC_MANAGER_HOST`：Web 管理服务监听地址
- `FRPC_MANAGER_PORT`：Web 管理服务监听端口
- `FRPC_WINDOWS_SERVICE_NAME`：Windows 服务名
- `FRPC_BIN_PATH`：本地 `frpc.exe` 路径
- `FRPC_PROCESS_PID_PATH`：本地 FRPC 进程 PID 文件
- `FRPC_PROCESS_LOG_PATH`：本地 FRPC 进程日志文件

## 本地开发

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python app.py
```

默认监听：

```text
http://127.0.0.1:9080
```

如需指定端口：

```bash
set FRPC_MANAGER_HOST=127.0.0.1
set FRPC_MANAGER_PORT=5198
.venv/Scripts/python app.py
```

## 构建 Windows 服务控制台

```bash
dotnet build desktop/FrpcServiceConsole/FrpcServiceConsole.csproj
```

构建产物位于：

```text
desktop/FrpcServiceConsole/bin/Debug/net10.0-windows/
```

## 部署

将仓库拉到目标机器后执行：

```bash
cd frpc-lite-manager
chmod +x deploy/install.sh
sudo bash deploy/install.sh
```

执行完成后会：

- 同步代码到 `/opt/frpc-lite-manager`
- 创建虚拟环境
- 安装依赖
- 安装并启动 `frpc-lite-manager.service`

## 数据模型

### 管理状态文件

管理侧完整数据源，保存：

- 所有服务端连接（`servers`）
- 所有规则及其 `serverId` 分配
- 是否启用
- 分组
- 标签

### frpc.toml

每个服务端独享一份运行侧生效配置，只保留分配给它的启用规则；“全部服务器”规则会写入每一份配置。

这种多文件策略可以同时满足：

- 页面长期保存完整规则库和服务端配置
- 临时关闭某条规则而不删除
- 为多个 FRPS 节点分别生成标准 `frpc.toml`

## 建议扩展方向

- 分组折叠显示
- 分组批量启用 / 禁用
- 操作日志审计
- 配置版本回滚
- 按服务端分别管理 FRPC 运行实例
