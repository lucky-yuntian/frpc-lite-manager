# FRPC Lite Manager 开发文档

本目录用于沉淀 FRPC Lite Manager 的项目背景、代码结构、数据模型、接口约定和后续开发计划，方便继续迭代时快速建立上下文。

## 文档索引

- [项目背景](./project-background.md)：项目定位、目标场景、核心能力和边界。
- [代码架构](./architecture.md)：技术栈、文件结构、前后端数据流和关键函数。
- [数据模型](./data-model.md)：管理状态 JSON、FRPC TOML、规则字段和持久化策略。
- [API 参考](./api-reference.md)：当前 Flask API 的请求、响应和副作用。
- [开发指南](./development-guide.md)：本地运行、部署、验证方式、风险点和扩展建议。

## 当前项目速览

FRPC Lite Manager 是一个单文件 Flask Web 管理器，用于在单机或小规模场景下管理 `frpc.service` 与 `/opt/frp/frpc.toml`。它额外维护 `/opt/frp/frpc-lite-manager.json` 作为管理侧完整状态，因此可以保留已禁用规则、分组和标签，而只把启用规则写入实际生效的 FRPC TOML。

核心代码集中在仓库根目录的 `app.py`：

- 内嵌 HTML/CSS/JavaScript 页面。
- 提供 `/api/*` JSON 接口。
- 读写 `/opt/frp/frpc.toml` 和 `/opt/frp/frpc-lite-manager.json`。
- 通过 `systemctl` 和 `journalctl` 管理、查看 `frpc.service`。

部署相关文件在 `deploy/`：

- `deploy/install.sh`：同步代码到 `/opt/frpc-lite-manager`，创建虚拟环境，安装依赖并启用 systemd 服务。
- `deploy/frpc-lite-manager.service`：管理页自身的 systemd unit。

