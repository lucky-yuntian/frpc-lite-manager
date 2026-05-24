# FRPC Lite Manager

轻量 FRPC 管理工具，包含一个 Web 管理页和一个 Windows 服务控制台，适合单机或小规模内网穿透场景。

项目会同时管理两份数据：

- 生效配置：`frpc.toml`
- 管理状态：`frpc-lite-manager.json` / `.local/state.json`

其中 `frpc.toml` 只写入已启用规则；管理状态文件保存完整规则数据，包括已禁用规则、分组、标签等信息。

## 当前功能

### Web 管理页

- 读取、预览、保存 FRPC 配置
- 新增、编辑、复制、删除代理规则
- 批量启用、禁用、删除、复制规则
- 按名称、协议、端口、域名、分组、标签筛选
- 规则编辑抽屉可关闭，关闭后主列表自动扩展宽度
- 右侧状态面板可折叠，折叠后使用右上侧边按钮恢复，不覆盖内容
- 查看运行状态、规则统计、日志、告警、配置版本和系统设置
- 保存并重启使用真实后端接口，不做前端模拟
- 重启时显示带背景虚化和完成动画的状态弹窗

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

- 配置文件：`/opt/frp/frpc.toml`
- 状态文件：`/opt/frp/frpc-lite-manager.json`
- 受管服务：`frpc.service`
- 管理页端口：`9080`

Windows 本地开发默认值：

- 配置文件：`.local/frpc.toml`
- 状态文件：`.local/state.json`
- FRPC 可执行文件：`.local/frpc.exe`
- 服务控制台默认端口：`5198`

## 环境变量

常用环境变量：

- `FRPC_CONFIG_PATH`：FRPC 配置文件路径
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

- 所有规则
- 是否启用
- 分组
- 标签

### frpc.toml

运行侧生效配置，只保留启用中的规则。

这种双文件策略可以同时满足：

- 页面长期保存完整规则库
- 临时关闭某条规则
- 不破坏现有 FRPC 使用习惯

## 建议扩展方向

- 分组折叠显示
- 分组批量启用 / 禁用
- 操作日志审计
- 配置版本回滚
- 保存前差异对比
