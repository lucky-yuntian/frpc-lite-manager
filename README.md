# FRPC Lite Manager

轻量但实用的 FRP 客户端管理页，面向单机 / 小规模 FRPC 场景。

它会同时管理两份文件：

- 生效配置：`/opt/frp/frpc.toml`
- 管理状态：`/opt/frp/frpc-lite-manager.json`

其中：
- `frpc.toml` 只写入**已启用**的规则
- `frpc-lite-manager.json` 保存管理页里的完整规则数据，包括：
  - 已启用规则
  - 已禁用规则
  - 分组
  - 标签

这意味着现在支持：**临时禁用规则，但不删除规则本身**。

---

## 当前功能

### 基础能力
- 读取 / 保存 `frpc.toml`
- 管理 `frpc.service`
- 查看最近日志
- 保存后可直接重启 FRPC

### 规则编辑
- 多规则同时编辑
- 卡片视图 / 表格视图切换
- 按名称 / 协议 / 端口 / 域名 / 分组 / 标签筛选
- 按分组 + 名称排序
- 批量选择
- 复制选中规则
- 删除选中规则
- 导入 JSON
- 导出 JSON

### 安全与可用性增强
- 保存前校验
- 保存前 TOML 预览
- 每条规则单独显示端口可达检测
- 规则启停开关（禁用后不写入 `frpc.toml`）
- 规则分组
- 规则标签
- 兼容无 `crypto.randomUUID()` 的旧环境

---

## 默认行为

- 管理配置：`/opt/frp/frpc.toml`
- 状态文件：`/opt/frp/frpc-lite-manager.json`
- 受管服务：`frpc.service`
- 管理页服务：`frpc-lite-manager.service`
- 管理页端口：`9080`

---

## 本地开发

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

启动后默认监听：

```bash
http://127.0.0.1:9080
```

---

## 一把部署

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

---

## 服务文件

- `deploy/frpc-lite-manager.service`

## 安装脚本

- `deploy/install.sh`

---

## 当前数据模型说明

### 为什么新增 `frpc-lite-manager.json`

如果只维护 `frpc.toml`，那么“禁用规则但保留规则”这件事很难做好，因为 `frpc.toml` 本身只表示当前生效配置。

所以现在采用双文件策略：

### 1. `frpc-lite-manager.json`
管理侧完整数据源，保留：
- 所有规则
- 是否启用
- 分组
- 标签

### 2. `frpc.toml`
运行侧生效配置，只保留启用中的规则。

这样可以同时满足：
- 页面里长期保存完整规则库
- 临时关闭某条规则
- 不破坏现有 FRPC 使用习惯

---

## 适合继续扩展的方向

如果后续继续增强，优先建议：

- 按分组折叠显示
- 分组批量启用 / 禁用
- 修改历史 / 操作日志
- 配置版本回滚
- 保存前差异对比（diff）
- FRPS 多环境切换
