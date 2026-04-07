# FRPC Lite Manager

轻量 FRP 客户端管理页，直接读写本机 `frpc.toml`。

## 这版重点
- 更现代的管理 UI
- 多规则编辑更顺手
- 转发规则列表更清晰
- 仓库内自带 systemd 服务文件和安装脚本
- 本地 git 拉取后可直接一把部署

## 默认行为
- 管理配置：`/opt/frp/frpc.toml`
- 受管服务：`frpc.service`
- 管理页端口：`9080`

## 本地开发
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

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

## 服务文件
- `deploy/frpc-lite-manager.service`

## 安装脚本
- `deploy/install.sh`

## 建议后续补充
如果你以后要继续扩展，可以再加：
- 配置版本历史
- 规则导入/导出
- 规则启停开关
- 端口占用检测
- FRPS 多环境切换
