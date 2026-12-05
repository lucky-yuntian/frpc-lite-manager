from flask import Flask, request, jsonify, render_template, render_template_string
import json
import os
import sys
import tomllib
import subprocess
import socket
import atexit
import shutil
import re
import textwrap
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime
from threading import Lock

APP = Flask(__name__)
ROOT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get('FRPC_CONFIG_PATH', '/opt/frp/frpc.toml'))
STATE_PATH = Path(os.environ.get('FRPC_MANAGER_STATE_PATH', '/opt/frp/frpc-lite-manager.json'))
SERVICE_NAME = os.environ.get('FRPC_SERVICE_NAME', 'frpc.service')
WINDOWS_SERVICE_NAME = os.environ.get('FRPC_WINDOWS_SERVICE_NAME', '')
FRPC_BIN_PATH = os.environ.get('FRPC_BIN_PATH', '')
FRPC_PROCESS_PID_PATH = Path(os.environ.get('FRPC_PROCESS_PID_PATH', '.local/frpc.pid'))
FRPC_PROCESS_LOG_PATH = Path(os.environ.get('FRPC_PROCESS_LOG_PATH', '.local/frpc-process.log'))
PID_PATH = Path(os.environ.get('FRPC_MANAGER_PID_PATH', '.local/manager.pid'))
CONSOLE_SERVICE_PID_PATH = Path(os.environ.get('FRPC_CONSOLE_SERVICE_PID_PATH', '.local/console-service.pid'))
CONSOLE_LOG_PATH = Path(os.environ.get('FRPC_CONSOLE_LOG_PATH', '.local/console.log'))
MANAGER_LOG_PATH = Path(os.environ.get('FRPC_MANAGER_LOG_PATH', '.local/manager.log'))
MANAGER_STDOUT_LOG_PATH = Path(os.environ.get('FRPC_MANAGER_STDOUT_LOG_PATH', '.local/manager.stdout.log'))
MANAGER_STDERR_LOG_PATH = Path(os.environ.get('FRPC_MANAGER_STDERR_LOG_PATH', '.local/manager.stderr.log'))
MANAGER_HOST = os.environ.get('FRPC_MANAGER_HOST', '0.0.0.0')
MANAGER_PORT = int(os.environ.get('FRPC_MANAGER_PORT', '9080'))
MANAGER_STARTED_AT = datetime.now()
MANAGER_LOCK = Lock()
MANAGER_METRICS = {
    'requests': 0,
    'bytes_in': 0,
    'bytes_out': 0,
}
DEFAULT_SETTINGS = {
    'portLimit': 30,
}
SERVER_ALL = 'all'
LEGACY_SERVER_ID = 'srv-default'
LEGACY_SERVER_NAME = '默认服务端'
SECONDARY_UNIT_DIR = Path('/etc/systemd/system')
SECONDARY_SERVICE_UNIT_PATH = SECONDARY_UNIT_DIR / 'frpc-server@.service'
SECONDARY_PATH_UNIT_PATH = SECONDARY_UNIT_DIR / 'frpc-server@.path'
SECONDARY_RELOAD_UNIT_PATH = SECONDARY_UNIT_DIR / 'frpc-server-reload@.service'


def append_manager_log(message: str):
    try:
        MANAGER_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with MANAGER_LOG_PATH.open('a', encoding='utf-8') as f:
            f.write(f'[{stamp}] {message}\n')
    except Exception:
        pass


def read_log_tail(path: Path, max_lines: int = 180) -> str:
    try:
        if not path.exists():
            return ''
        text = path.read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return ''
    lines = text.splitlines()
    if len(lines) > max_lines:
        lines = lines[-max_lines:]
    return '\n'.join(lines).strip()


def build_log_bundle():
    sections = []
    for label, path in [
        ('管理日志', MANAGER_LOG_PATH),
        ('管理标准输出', MANAGER_STDOUT_LOG_PATH),
        ('管理标准错误', MANAGER_STDERR_LOG_PATH),
        ('FRPC 进程日志', FRPC_PROCESS_LOG_PATH),
    ]:
        text = read_log_tail(path)
        if text:
            sections.append(f'===== {label} ({path}) =====\n{text}')

    if sections:
        return '\n\n'.join(sections)

    return ''


def schedule_manager_restart():
    script = str(Path(__file__).resolve())
    root = str(ROOT_DIR)
    parent_pid = os.getpid()
    host = MANAGER_HOST
    port = MANAGER_PORT
    stdout_path = str(MANAGER_STDOUT_LOG_PATH)
    stderr_path = str(MANAGER_STDERR_LOG_PATH)
    helper_code = r'''
import os
import signal
import socket
import subprocess
import sys
import time

parent_pid = int(sys.argv[1])
script = sys.argv[2]
root = sys.argv[3]
host = sys.argv[4]
port = int(sys.argv[5])
stdout_path = sys.argv[6]
stderr_path = sys.argv[7]

def port_is_free():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(0.25)
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()

time.sleep(1.0)
try:
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(parent_pid), '/F'], capture_output=True, text=True)
    else:
        os.kill(parent_pid, signal.SIGTERM)
except Exception:
    pass

deadline = time.time() + 20
while time.time() < deadline:
    if port_is_free():
        break
    time.sleep(0.25)

os.makedirs(os.path.dirname(stdout_path), exist_ok=True)
env = os.environ.copy()
env['PYTHONUNBUFFERED'] = '1'
flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
with open(stdout_path, 'ab', buffering=0) as stdout, open(stderr_path, 'ab', buffering=0) as stderr:
    subprocess.Popen([sys.executable, script], cwd=root, env=env, stdout=stdout, stderr=stderr, creationflags=flags)
'''
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    subprocess.Popen(
        [sys.executable, '-c', helper_code, str(parent_pid), script, root, host, str(port), stdout_path, stderr_path],
        cwd=str(ROOT_DIR),
        env=os.environ.copy(),
        creationflags=flags,
    )
    append_manager_log('已安排管理服务重启')
    return True, '配置已保存；管理服务已安排重启'


def remove_pid_file(path: Path):
    try:
        if path.exists() and path.read_text(encoding='utf-8').strip() == str(os.getpid()):
            path.unlink()
    except Exception:
        pass


def register_pid():
    try:
        PID_PATH.parent.mkdir(parents=True, exist_ok=True)
        PID_PATH.write_text(str(os.getpid()), encoding='utf-8')
        if os.environ.get('FRPC_CONSOLE_SERVICE_PID_PATH'):
            CONSOLE_SERVICE_PID_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONSOLE_SERVICE_PID_PATH.write_text(str(os.getpid()), encoding='utf-8')
    except Exception:
        pass


def cleanup_pid():
    remove_pid_file(PID_PATH)
    if os.environ.get('FRPC_CONSOLE_SERVICE_PID_PATH'):
        remove_pid_file(CONSOLE_SERVICE_PID_PATH)


register_pid()
atexit.register(cleanup_pid)
append_manager_log(f'管理服务已启动，PID {os.getpid()}，监听 {MANAGER_HOST}:{MANAGER_PORT}')

HTML = r'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>FRPC Lite Manager</title>
  <style>
    :root {
      --card: rgba(17, 24, 39, .72); --line: rgba(148, 163, 184, .16); --text: #e5eefc;
      --muted: #8fa2c9; --soft: #c4d3ee; --primary: #5b8cff; --primary-2: #7c5cff;
      --success: #22c55e; --warning: #f59e0b; --danger: #ef4444; --shadow: 0 20px 60px rgba(0,0,0,.34);
    }
    * { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; }
    body {
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
      color: var(--text);
      background:
        radial-gradient(circle at top left, rgba(91,140,255,.18), transparent 28%),
        radial-gradient(circle at top right, rgba(124,92,255,.16), transparent 25%),
        linear-gradient(180deg, #07101f 0%, #0a1327 50%, #0a1220 100%);
      min-height: 100vh;
    }
    .shell { max-width: 1540px; margin: 0 auto; padding: 24px; }
    .hero { display:grid; grid-template-columns:1.35fr .85fr; gap:16px; margin-bottom:16px; }
    .hero-card, .side-card, .section {
      background: var(--card); border: 1px solid var(--line); border-radius: 22px; box-shadow: var(--shadow); backdrop-filter: blur(14px);
    }
    .hero-card { padding:18px 20px; position:relative; overflow:hidden; }
    .hero-card::after {
      content:''; position:absolute; inset:auto -70px -70px auto; width:180px; height:180px;
      background: radial-gradient(circle, rgba(91,140,255,.22), transparent 68%);
    }
    .eyebrow {
      display:inline-flex; align-items:center; gap:8px; font-size:11px; letter-spacing:.08em; text-transform:uppercase;
      color:#b8c6e7; padding:7px 10px; border:1px solid rgba(255,255,255,.08); border-radius:999px; background:rgba(255,255,255,.04);
    }
    .title { font-size:28px; font-weight:800; margin:12px 0 6px; }
    .sub { color:var(--muted); line-height:1.6; max-width:760px; font-size:14px; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
    .hero-bottom, .top-actions, .action-row, .editor-actions { display:flex; flex-wrap:wrap; gap:8px; }
    .hero-bottom { margin-top:14px; }
    .metric { min-width:150px; padding:10px 12px; border-radius:16px; background:rgba(8,15,30,.52); border:1px solid var(--line); }
    .metric-label { color:var(--muted); font-size:11px; margin-bottom:4px; }
    .metric-value { font-weight:700; font-size:13px; }
    .side-card { padding:16px; display:flex; flex-direction:column; gap:10px; justify-content:space-between; }
    .status-list { display:grid; gap:8px; }
    .status-pill { display:flex; justify-content:space-between; align-items:center; padding:10px 12px; border-radius:14px; background:rgba(8,15,30,.5); border:1px solid var(--line); font-size:13px; }
    .ok { color:#86efac; } .warn { color:#fcd34d; } .danger-text { color:#fda4af; }
    .layout { display:grid; grid-template-columns:minmax(0,1.45fr) minmax(360px,.9fr); gap:18px; align-items:start; }
    .section { padding:20px; }
    .section-head { display:flex; justify-content:space-between; align-items:center; gap:12px; margin-bottom:16px; }
    .section-title { font-size:20px; font-weight:800; }
    .section-desc { color:var(--muted); font-size:13px; margin-top:4px; }
    .grid-2, .grid-3, .grid-4 { display:grid; gap:12px; }
    .grid-2 { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .grid-3 { grid-template-columns:repeat(3,minmax(0,1fr)); }
    .grid-4 { grid-template-columns:repeat(4,minmax(0,1fr)); }
    .field label { display:block; font-size:12px; color:var(--muted); margin-bottom:6px; }
    input, select, textarea {
      width:100%; border:1px solid rgba(148,163,184,.18); background:rgba(4,12,24,.8); color:var(--text);
      border-radius:14px; padding:11px 12px; outline:none; transition:.18s ease; font:inherit;
    }
    input:focus, select:focus, textarea:focus { border-color:rgba(91,140,255,.65); box-shadow:0 0 0 3px rgba(91,140,255,.18); }
    textarea { min-height:240px; resize:vertical; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; line-height:1.55; font-size:12px; }
    button { border:none; border-radius:14px; padding:10px 14px; font-weight:700; cursor:pointer; transition:transform .14s ease; }
    button:hover { transform:translateY(-1px); } button:active { transform:translateY(0); }
    .btn-primary { color:#fff; background:linear-gradient(135deg,var(--primary),var(--primary-2)); box-shadow:0 12px 26px rgba(91,140,255,.28); }
    .btn-soft { color:var(--soft); background:rgba(255,255,255,.04); border:1px solid var(--line); }
    .btn-danger { color:#fff; background:linear-gradient(135deg,#ef4444,#dc2626); }
    .btn-warn { color:#fff; background:linear-gradient(135deg,#f59e0b,#d97706); }
    .rule-toolbar { display:flex; flex-wrap:wrap; gap:10px; margin:14px 0 12px; align-items:center; }
    .search { flex:1; min-width:220px; }
    .summary { color:var(--muted); font-size:13px; }
    .chips { display:flex; flex-wrap:wrap; gap:8px; }
    .chip { padding:6px 10px; border-radius:999px; font-size:12px; border:1px solid var(--line); background:rgba(255,255,255,.03); color:var(--soft); }
    .chip.bad { border-color:rgba(239,68,68,.28); color:#fecaca; background:rgba(239,68,68,.08); }
    .chip.good { border-color:rgba(34,197,94,.28); color:#bbf7d0; background:rgba(34,197,94,.08); }
    .chip.group { border-color:rgba(91,140,255,.28); color:#cfe0ff; background:rgba(91,140,255,.08); }
    .chip.tagx { border-color:rgba(124,92,255,.28); color:#ddd0ff; background:rgba(124,92,255,.10); }
    .rules { display:grid; gap:12px; }
    .rule-card { border:1px solid var(--line); border-radius:18px; background:rgba(8,15,30,.55); overflow:hidden; }
    .rule-card.disabled { opacity:.72; }
    .rule-top { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:12px; align-items:start; padding:16px 16px 0; }
    .rule-name-row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:8px; }
    .tag { display:inline-flex; align-items:center; gap:6px; border-radius:999px; padding:5px 10px; font-size:12px; background:rgba(91,140,255,.12); border:1px solid rgba(91,140,255,.25); color:#cfe0ff; }
    .tag.tcp { background:rgba(34,197,94,.12); border-color:rgba(34,197,94,.26); color:#b8f4ca; }
    .tag.http { background:rgba(245,158,11,.12); border-color:rgba(245,158,11,.26); color:#fde2ad; }
    .tag.https { background:rgba(124,92,255,.14); border-color:rgba(124,92,255,.24); color:#ddd0ff; }
    .toggle { display:inline-flex; align-items:center; gap:8px; color:var(--muted); font-size:12px; }
    .toggle input { width:auto; }
    .route-line { color:var(--soft); font-size:14px; line-height:1.6; word-break:break-all; }
    .rule-actions { display:flex; gap:8px; flex-wrap:wrap; }
    .rule-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; padding:16px; }
    .mini { padding:11px 12px; border-radius:16px; border:1px solid var(--line); background:rgba(255,255,255,.02); }
    .mini-label { color:var(--muted); font-size:12px; margin-bottom:6px; }
    .mini-value { font-size:13px; color:var(--soft); word-break:break-all; }
    .empty { padding:22px; text-align:center; color:var(--muted); border:1px dashed rgba(148,163,184,.25); border-radius:18px; background:rgba(255,255,255,.02); }
    .table-wrap { overflow:auto; border:1px solid var(--line); border-radius:18px; background:rgba(8,15,30,.55); }
    table { width:100%; border-collapse:collapse; min-width:1200px; }
    th, td { padding:12px 14px; border-bottom:1px solid rgba(148,163,184,.12); text-align:left; font-size:14px; vertical-align:middle; }
    th { color:var(--muted); font-weight:700; background:rgba(255,255,255,.02); }
    tr:hover td { background:rgba(255,255,255,.02); }
    .rule-errors { margin:0 16px 16px; padding:12px 14px; border-radius:14px; border:1px solid rgba(239,68,68,.22); background:rgba(239,68,68,.08); }
    .rule-errors ul { margin:6px 0 0 18px; padding:0; color:#fecaca; }
    .logbox, .previewbox { white-space:pre-wrap; background:rgba(4,12,24,.82); border:1px solid var(--line); border-radius:18px; padding:14px; max-height:400px; overflow:auto; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:12px; line-height:1.58; color:#dbe6ff; }
    .toast { position:fixed; right:18px; bottom:18px; max-width:360px; padding:14px 16px; border-radius:16px; border:1px solid var(--line); background:rgba(15,23,42,.94); box-shadow:var(--shadow); color:var(--text); opacity:0; transform:translateY(10px); pointer-events:none; transition:.2s ease; z-index:9999; }
    .toast.show { opacity:1; transform:translateY(0); }
    .toast.success { border-color:rgba(34,197,94,.34); }
    .toast.error { border-color:rgba(239,68,68,.34); }
    .hidden { display:none !important; }
    @media (max-width: 1160px) { .hero, .layout { grid-template-columns:1fr; } }
    @media (max-width: 860px) {
      .grid-2, .grid-3, .grid-4, .rule-grid { grid-template-columns:1fr; }
      .shell { padding:16px; } .title { font-size:26px; }
    }
  </style>
</head>
<body>
  <div class="shell">
    <div class="hero">
      <div class="hero-card">
        <div class="eyebrow">FRP Client · Lite Manager</div>
        <div class="title">分组 / 标签 / 启停版 FRPC 管理页</div>
        <div class="sub">这版继续增强：<b>顶部更紧凑</b>、<b>端口检测下沉到规则</b>、<b>规则启停</b>、<b>规则分组与标签</b>。</div>
        <div class="hero-bottom">
          <div class="metric"><div class="metric-label">配置文件</div><div class="metric-value mono">/opt/frp/frpc.toml</div></div>
          <div class="metric"><div class="metric-label">状态文件</div><div class="metric-value mono">/opt/frp/frpc-lite-manager.json</div></div>
          <div class="metric"><div class="metric-label">受管服务</div><div class="metric-value mono">frpc.service</div></div>
        </div>
      </div>
      <div class="side-card">
        <div>
          <div class="section-title">运行状态</div>
          <div class="section-desc">更紧凑，只放全局状态；端口检测改到每条规则里。</div>
        </div>
        <div class="status-list" id="statusPills"></div>
        <div id="diagnostics" class="chips"></div>
        <div class="top-actions">
          <button class="btn-soft" onclick="refreshAll()">刷新全部</button>
          <button class="btn-soft" onclick="runValidation()">校验规则</button>
          <button class="btn-soft" onclick="previewToml()">预览 TOML</button>
          <button class="btn-primary" onclick="restartService()">保存并重启</button>
        </div>
      </div>
    </div>

    <div class="layout">
      <div class="section">
        <div class="section-head">
          <div>
            <div class="section-title">FRPS 连接设置</div>
            <div class="section-desc">先配连接，再统一管理所有转发规则。</div>
          </div>
        </div>
        <div class="grid-2">
          <div class="field"><label>服务端地址</label><input id="serverAddr" placeholder="例如 frps.example.com" /></div>
          <div class="field"><label>服务端端口</label><input id="serverPort" type="number" placeholder="例如 7000" /></div>
        </div>
        <div class="grid-2" style="margin-top:12px;">
          <div class="field"><label>Token</label><input id="token" placeholder="输入 auth token" /></div>
          <div class="field"><label>TLS</label><select id="tlsEnable"><option value="true">开启</option><option value="false">关闭</option></select></div>
        </div>

        <div class="section-head" style="margin-top:26px; margin-bottom:10px;">
          <div>
            <div class="section-title">转发规则</div>
            <div class="section-desc">支持启停、分组、标签、表格/卡片视图、批量操作。</div>
          </div>
          <div class="action-row">
            <button class="btn-soft" onclick="setViewMode('cards')">卡片视图</button>
            <button class="btn-soft" onclick="setViewMode('table')">表格视图</button>
            <button class="btn-soft" onclick="duplicateSelected()">复制选中</button>
            <button class="btn-warn" onclick="deleteSelected()">删除选中</button>
            <button class="btn-soft" onclick="sortRules()">按名称排序</button>
            <button class="btn-soft" onclick="exportRules()">导出 JSON</button>
            <button class="btn-soft" onclick="document.getElementById('importFile').click()">导入 JSON</button>
            <button class="btn-primary" onclick="addProxy()">+ 新增规则</button>
            <input id="importFile" type="file" accept="application/json" class="hidden" onchange="importRules(event)" />
          </div>
        </div>

        <div class="rule-toolbar">
          <input id="searchInput" class="search" placeholder="按名称 / 协议 / 端口 / 域名 / 分组 / 标签筛选规则" oninput="renderRules()" />
          <label style="display:flex;align-items:center;gap:8px;color:var(--muted);font-size:13px;"><input type="checkbox" id="checkAll" style="width:auto;" onchange="toggleCheckAll(this.checked)" /> 全选当前结果</label>
          <div class="summary" id="ruleSummary">共 0 条规则</div>
        </div>

        <div id="rules" class="rules"></div>

        <div class="editor-actions" style="margin-top:18px;">
          <button class="btn-primary" onclick="saveConfig()">保存配置</button>
          <button class="btn-soft" onclick="previewToml()">预览 TOML</button>
          <button class="btn-soft" onclick="runValidation()">校验规则</button>
          <button class="btn-soft" onclick="loadConfig()">放弃修改并重载</button>
        </div>
      </div>

      <div style="display:grid; gap:18px;">
        <div class="section">
          <div class="section-head"><div><div class="section-title">保存前 TOML 预览</div><div class="section-desc">只会写入“已启用”的规则；禁用规则仅保留在管理状态文件中。</div></div></div>
          <div class="previewbox" id="previewView">点“预览 TOML”后生成...</div>
        </div>
        <div class="section">
          <div class="section-head"><div><div class="section-title">当前 TOML</div><div class="section-desc">磁盘中的真实生效配置，保存后自动刷新。</div></div></div>
          <textarea id="tomlView" readonly></textarea>
        </div>
        <div class="section">
          <div class="section-head"><div><div class="section-title">最近日志</div><div class="section-desc">从 journalctl 抓取 frpc 最近日志。</div></div></div>
          <div class="logbox" id="logView">加载中...</div>
        </div>
      </div>
    </div>
  </div>

  <div id="toast" class="toast"></div>

  <script>
    let proxies = [];
    let viewMode = localStorage.getItem('frpc-view-mode') || 'cards';
    let latestValidation = { errors: [], warnings: [], portChecks: [] };

    function showToast(message, type='success') {
      const el = document.getElementById('toast');
      el.textContent = message; el.className = `toast show ${type}`;
      clearTimeout(window.__toastTimer); window.__toastTimer = setTimeout(() => { el.className = 'toast'; }, 2600);
    }
    function uid() { try { if (window.crypto && crypto.randomUUID) return crypto.randomUUID(); } catch (e) {} return 'rule-' + Date.now() + '-' + Math.random().toString(16).slice(2); }
    function escapeHtml(str='') { return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'); }

    function routeSummary(p) {
      if (p.type === 'tcp') return `<span class="mono">${escapeHtml(p.localIP || '127.0.0.1')}:${escapeHtml(p.localPort || '')}</span> → <span class="mono">remote:${escapeHtml(p.remotePort || '')}</span>`;
      const domains = (p.customDomains || []).join(', ') || '未填写域名';
      return `<span class="mono">${escapeHtml(p.localIP || '127.0.0.1')}:${escapeHtml(p.localPort || '')}</span> → <span class="mono">${escapeHtml(domains)}</span>`;
    }

    function normalizeProxy(p={}) {
      return {
        _id: p._id || uid(), selected: !!p.selected, enabled: p.enabled !== false,
        name: p.name || '', type: p.type || 'tcp', localIP: p.localIP || '127.0.0.1',
        localPort: p.localPort || '', remotePort: p.remotePort || '', customDomains: Array.isArray(p.customDomains) ? p.customDomains : [],
        group: p.group || '', tags: Array.isArray(p.tags) ? p.tags : []
      };
    }

    function setViewMode(mode) { viewMode = mode; localStorage.setItem('frpc-view-mode', mode); renderRules(); }
    function addProxy(p={}) { proxies.unshift(normalizeProxy(p)); renderRules(); }

    function updateProxy(id, key, value) {
      const item = proxies.find(p => p._id === id); if (!item) return;
      if (key === 'localPort' || key === 'remotePort') item[key] = value === '' ? '' : Number(value);
      else if (key === 'customDomains') item.customDomains = value.split(',').map(s => s.trim()).filter(Boolean);
      else if (key === 'tags') item.tags = value.split(',').map(s => s.trim()).filter(Boolean);
      else if (key === 'selected' || key === 'enabled') item[key] = !!value;
      else item[key] = value;
      renderRules(false);
    }

    function removeProxy(id) { proxies = proxies.filter(p => p._id !== id); renderRules(); }
    function duplicateSelected() {
      const picked = proxies.filter(p => p.selected); if (!picked.length) return showToast('先勾选至少一条规则', 'error');
      const copies = picked.map(p => normalizeProxy({ ...p, selected:false, name: p.name ? `${p.name}-copy` : 'rule-copy' }));
      proxies = [...copies, ...proxies]; renderRules(); showToast(`已复制 ${copies.length} 条规则`);
    }
    function deleteSelected() {
      const count = proxies.filter(p => p.selected).length; if (!count) return showToast('先勾选至少一条规则', 'error');
      if (!confirm(`确认删除选中的 ${count} 条规则？`)) return;
      proxies = proxies.filter(p => !p.selected); renderRules(); showToast(`已删除 ${count} 条规则`);
    }
    function sortRules() { proxies.sort((a,b) => (a.group||'').localeCompare(b.group||'', 'zh-Hans-CN') || (a.name||'').localeCompare(b.name||'', 'zh-Hans-CN')); renderRules(); showToast('已按分组+名称排序'); }

    function exportRules() {
      const data = { exportedAt: new Date().toISOString(), proxies: proxies.map(({_id, selected, ...rest}) => rest) };
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'frpc-rules.json'; a.click(); URL.revokeObjectURL(url);
      showToast('已导出规则 JSON');
    }

    function importRules(event) {
      const file = event.target.files && event.target.files[0]; if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const parsed = JSON.parse(reader.result); const list = Array.isArray(parsed) ? parsed : (parsed.proxies || []);
          if (!Array.isArray(list)) throw new Error('格式不正确'); proxies = list.map(normalizeProxy); renderRules(); showToast(`已导入 ${proxies.length} 条规则`);
        } catch (e) { showToast('导入失败：JSON 格式不正确', 'error'); }
        finally { event.target.value = ''; }
      };
      reader.readAsText(file);
    }

    function filteredRules() {
      const q = document.getElementById('searchInput').value.trim().toLowerCase();
      if (!q) return proxies;
      return proxies.filter(p => [p.name, p.type, p.localIP, p.localPort, p.remotePort, p.group, ...(p.tags || []), ...(p.customDomains || [])].join(' ').toLowerCase().includes(q));
    }
    function toggleCheckAll(checked) { filteredRules().forEach(p => p.selected = checked); renderRules(false); }
    function prefillClone(id) { const item = proxies.find(p => p._id === id); if (!item) return; addProxy({ ...item, selected:false, name:item.name ? `${item.name}-copy` : 'rule-copy' }); showToast('已克隆规则'); }

    function validationIssuesMap() {
      const map = {};
      (latestValidation.errors || []).forEach(msg => { const m = msg.match(/^\[(.*?)\]/); if (!m) return; const key = m[1]; (map[key] ||= []).push(msg.replace(/^\[(.*?)\]\s*/, '')); });
      return map;
    }
    function portCheckMap() {
      const map = {};
      (latestValidation.portChecks || []).forEach(p => { map[p.name] = p; });
      return map;
    }
    function renderRuleChips(p) {
      const checks = portCheckMap();
      const port = checks[p.name];
      const chips = [];
      chips.push(`<span class="chip ${p.enabled ? 'good' : 'bad'}">${p.enabled ? '已启用' : '已禁用'}</span>`);
      if (p.group) chips.push(`<span class="chip group">分组：${escapeHtml(p.group)}</span>`);
      (p.tags || []).forEach(tag => chips.push(`<span class="chip tagx">#${escapeHtml(tag)}</span>`));
      if (port) chips.push(`<span class="chip ${port.reachable ? 'good' : 'bad'}">端口：${escapeHtml(port.host)}:${escapeHtml(port.port)} ${port.reachable ? '可达' : '不可达'}</span>`);
      return `<div class="chips">${chips.join('')}</div>`;
    }

    function renderCards(list) {
      const issueMap = validationIssuesMap();
      return list.map(p => {
        const domains = (p.customDomains || []).join(',');
        const typeClass = ['tcp','http','https'].includes(p.type) ? p.type : 'tcp';
        const errs = issueMap[p.name] || [];
        return `
        <div class="rule-card ${p.enabled ? '' : 'disabled'}">
          <div class="rule-top">
            <div>
              <div class="rule-name-row">
                <input type="checkbox" ${p.selected ? 'checked' : ''} onchange="updateProxy('${p._id}','selected', this.checked)" style="width:auto; margin:0 4px 0 0;" />
                <span class="tag ${typeClass}">${escapeHtml(p.type.toUpperCase())}</span>
                <strong>${escapeHtml(p.name || '未命名规则')}</strong>
                <label class="toggle"><input type="checkbox" ${p.enabled ? 'checked' : ''} onchange="updateProxy('${p._id}','enabled', this.checked)" /> 启用</label>
              </div>
              <div class="route-line">${routeSummary(p)}</div>
              <div style="margin-top:10px;">${renderRuleChips(p)}</div>
            </div>
            <div class="rule-actions"><button class="btn-soft" onclick="prefillClone('${p._id}')">克隆</button><button class="btn-danger" onclick="removeProxy('${p._id}')">删除</button></div>
          </div>
          <div class="rule-grid">
            <div class="field"><label>名称</label><input value="${escapeHtml(p.name)}" oninput="updateProxy('${p._id}','name', this.value)" /></div>
            <div class="field"><label>协议</label><select onchange="updateProxy('${p._id}','type', this.value)"><option value="tcp" ${p.type==='tcp'?'selected':''}>tcp</option><option value="http" ${p.type==='http'?'selected':''}>http</option><option value="https" ${p.type==='https'?'selected':''}>https</option></select></div>
            <div class="field"><label>分组</label><input value="${escapeHtml(p.group || '')}" oninput="updateProxy('${p._id}','group', this.value)" placeholder="例如 NAS / 媒体 / 面板" /></div>
            <div class="field"><label>标签（逗号分隔）</label><input value="${escapeHtml((p.tags || []).join(','))}" oninput="updateProxy('${p._id}','tags', this.value)" placeholder="例如 影音,重要,公网" /></div>
            <div class="field"><label>本地地址</label><input value="${escapeHtml(p.localIP)}" oninput="updateProxy('${p._id}','localIP', this.value)" /></div>
            <div class="field"><label>本地端口</label><input type="number" value="${escapeHtml(p.localPort)}" oninput="updateProxy('${p._id}','localPort', this.value)" /></div>
            <div class="field"><label>${p.type === 'tcp' ? '远端端口' : '域名（逗号分隔）'}</label>${p.type === 'tcp' ? `<input type="number" value="${escapeHtml(p.remotePort)}" oninput="updateProxy('${p._id}','remotePort', this.value)" />` : `<input value="${escapeHtml(domains)}" oninput="updateProxy('${p._id}','customDomains', this.value)" placeholder="例如 a.example.com,b.example.com" />`}</div>
            <div class="mini"><div class="mini-label">规则状态</div><div class="mini-value">${p.enabled ? '保存时会写入 frpc.toml 并生效' : '仅保留在管理页，不写入 frpc.toml'}</div></div>
          </div>
          ${errs.length ? `<div class="rule-errors"><strong>当前规则问题</strong><ul>${errs.map(e => `<li>${escapeHtml(e)}</li>`).join('')}</ul></div>` : ''}
        </div>`;
      }).join('');
    }

    function renderTable(list) {
      const checks = portCheckMap();
      return `
      <div class="table-wrap"><table><thead><tr><th>选择</th><th>启用</th><th>名称</th><th>分组</th><th>标签</th><th>协议</th><th>本地地址</th><th>本地端口</th><th>目标</th><th>端口检测</th><th>操作</th></tr></thead><tbody>
      ${list.map(p => {
        const port = checks[p.name];
        return `<tr>
          <td><input type="checkbox" ${p.selected ? 'checked' : ''} onchange="updateProxy('${p._id}','selected', this.checked)" style="width:auto;" /></td>
          <td><input type="checkbox" ${p.enabled ? 'checked' : ''} onchange="updateProxy('${p._id}','enabled', this.checked)" style="width:auto;" /></td>
          <td><input value="${escapeHtml(p.name)}" oninput="updateProxy('${p._id}','name', this.value)" /></td>
          <td><input value="${escapeHtml(p.group || '')}" oninput="updateProxy('${p._id}','group', this.value)" /></td>
          <td><input value="${escapeHtml((p.tags || []).join(','))}" oninput="updateProxy('${p._id}','tags', this.value)" /></td>
          <td><select onchange="updateProxy('${p._id}','type', this.value)"><option value="tcp" ${p.type==='tcp'?'selected':''}>tcp</option><option value="http" ${p.type==='http'?'selected':''}>http</option><option value="https" ${p.type==='https'?'selected':''}>https</option></select></td>
          <td><input value="${escapeHtml(p.localIP)}" oninput="updateProxy('${p._id}','localIP', this.value)" /></td>
          <td><input type="number" value="${escapeHtml(p.localPort)}" oninput="updateProxy('${p._id}','localPort', this.value)" /></td>
          <td>${p.type === 'tcp' ? `<input type="number" value="${escapeHtml(p.remotePort)}" oninput="updateProxy('${p._id}','remotePort', this.value)" placeholder="远端端口" />` : `<input value="${escapeHtml((p.customDomains || []).join(','))}" oninput="updateProxy('${p._id}','customDomains', this.value)" placeholder="域名，逗号分隔" />`}</td>
          <td>${port ? `<span class="chip ${port.reachable ? 'good' : 'bad'}">${port.reachable ? '可达' : '不可达'}</span>` : '-'}</td>
          <td><div style="display:flex;gap:8px;"><button class="btn-soft" onclick="prefillClone('${p._id}')">克隆</button><button class="btn-danger" onclick="removeProxy('${p._id}')">删</button></div></td>
        </tr>`;
      }).join('')}
      </tbody></table></div>`;
    }

    function renderRules(updateCheckAll=true) {
      const list = filteredRules();
      const enabledCount = proxies.filter(p => p.enabled).length;
      document.getElementById('ruleSummary').textContent = `共 ${proxies.length} 条规则，已启用 ${enabledCount} 条，当前显示 ${list.length} 条，已选 ${proxies.filter(p => p.selected).length} 条`;
      if (updateCheckAll) document.getElementById('checkAll').checked = list.length > 0 && list.every(p => p.selected);
      const wrap = document.getElementById('rules');
      if (!list.length) return wrap.innerHTML = '<div class="empty">没有匹配的规则。你可以新增规则，或调整筛选关键词。</div>';
      wrap.innerHTML = viewMode === 'table' ? renderTable(list) : renderCards(list);
    }

    function collectConfig() {
      return {
        server: {
          serverAddr: document.getElementById('serverAddr').value.trim(),
          serverPort: Number(document.getElementById('serverPort').value),
          token: document.getElementById('token').value,
          tlsEnable: document.getElementById('tlsEnable').value === 'true',
        },
        proxies: proxies.map(p => ({
          name: String(p.name || '').trim(), type: p.type, localIP: String(p.localIP || '127.0.0.1').trim(),
          localPort: p.localPort === '' ? null : Number(p.localPort), remotePort: p.remotePort === '' ? null : Number(p.remotePort),
          customDomains: (p.customDomains || []).map(s => s.trim()).filter(Boolean), enabled: !!p.enabled,
          group: String(p.group || '').trim(), tags: (p.tags || []).map(s => s.trim()).filter(Boolean)
        }))
      };
    }

    async function previewToml() {
      const res = await fetch('/api/build-toml', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig()) });
      const data = await res.json();
      if (!res.ok || !data.ok) return showToast(data.message || '生成预览失败', 'error');
      document.getElementById('previewView').textContent = data.toml || '';
      showToast('已生成 TOML 预览');
    }

    async function runValidation() {
      const res = await fetch('/api/validate', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig()) });
      const data = await res.json(); latestValidation = data; renderDiagnostics(data); renderRules(false);
      if ((data.errors || []).length) return showToast(`发现 ${data.errors.length} 个错误`, 'error');
      showToast(`校验通过，${(data.warnings || []).length} 条提醒`);
    }

    function renderDiagnostics(data) {
      const el = document.getElementById('diagnostics');
      const enabledCount = proxies.filter(p => p.enabled).length;
      const disabledCount = proxies.length - enabledCount;
      el.innerHTML = `
        <div class="chip ${(data.errors || []).length ? 'bad' : 'good'}">错误 ${(data.errors || []).length}</div>
        <div class="chip ${(data.warnings || []).length ? 'bad' : 'good'}">提醒 ${(data.warnings || []).length}</div>
        <div class="chip good">启用 ${enabledCount}</div>
        <div class="chip ${disabledCount ? 'bad' : 'good'}">禁用 ${disabledCount}</div>`;
    }

    async function loadConfig() {
      const res = await fetch('/api/config');
      const data = await res.json();
      document.getElementById('serverAddr').value = data.server.serverAddr || '';
      document.getElementById('serverPort').value = data.server.serverPort || '';
      document.getElementById('token').value = data.server.token || '';
      document.getElementById('tlsEnable').value = String(data.server.tlsEnable);
      document.getElementById('tomlView').value = data.toml || '';
      proxies = (data.proxies || []).map(normalizeProxy);
      if (!proxies.length) proxies = [normalizeProxy()];
      renderRules();
      await previewToml();
      await runValidation();
    }

    async function saveConfig() {
      const check = await fetch('/api/validate', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig()) });
      const checkData = await check.json(); latestValidation = checkData; renderDiagnostics(checkData); renderRules(false);
      if ((checkData.errors || []).length) return showToast('存在校验错误，先修正再保存', 'error');
      const res = await fetch('/api/config', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig()) });
      const data = await res.json();
      if (!res.ok || !data.ok) return showToast(data.message || '保存失败', 'error');
      showToast(data.message || '配置已保存');
      await refreshAll();
    }

    async function restartService() {
      const check = await fetch('/api/validate', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig()) });
      const checkData = await check.json(); latestValidation = checkData; renderDiagnostics(checkData); renderRules(false);
      if ((checkData.errors || []).length) return showToast('存在校验错误，先修正再重启', 'error');
      const saveRes = await fetch('/api/config', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig()) });
      const saveData = await saveRes.json();
      if (!saveRes.ok || !saveData.ok) return showToast(saveData.message || '保存失败', 'error');
      const res = await fetch('/api/restart', { method:'POST' });
      const data = await res.json();
      if (!res.ok || !data.ok) return showToast(data.message || '重启失败', 'error');
      showToast(data.message || 'frpc 已重启');
      await refreshAll();
    }

    async function loadStatus() {
      const res = await fetch('/api/status');
      const data = await res.json();
      document.getElementById('statusPills').innerHTML = `
        <div class="status-pill"><span>服务状态</span><b class="${data.active ? 'ok' : 'warn'}">${data.active ? '运行中' : '未运行'}</b></div>
        <div class="status-pill"><span>开机启动</span><b>${data.enabled ? '已启用' : '未启用'}</b></div>
        <div class="status-pill"><span>最近检查</span><b>${escapeHtml(data.checked_at)}</b></div>`;
    }
    async function loadLogs() { const res = await fetch('/api/logs'); const data = await res.json(); document.getElementById('logView').textContent = data.logs || ''; }
    async function refreshAll() { await Promise.all([loadConfig(), loadStatus(), loadLogs()]); }
    refreshAll().catch(err => { console.error(err); showToast('页面初始化失败，请刷新后重试', 'error'); });
  </script>
</body>
</html>'''


def normalize_rule(rule: dict):
    rule = rule if isinstance(rule, dict) else {}
    server_id = str(rule.get('serverId') or SERVER_ALL).strip() or SERVER_ALL
    return {
        'name': str(rule.get('name') or '').strip(),
        'type': str(rule.get('type') or 'tcp').lower(),
        'localIP': str(rule.get('localIP') or '127.0.0.1').strip(),
        'localPort': rule.get('localPort') or '',
        'remotePort': rule.get('remotePort') or '',
        'customDomains': list(rule.get('customDomains') or []),
        'enabled': rule.get('enabled', True) is not False,
        'group': str(rule.get('group') or '').strip(),
        'tags': list(rule.get('tags') or []),
        'serverId': server_id,
    }


def new_server_id():
    return f'srv-{uuid.uuid4().hex[:8]}'


def server_slug(name: str):
    slug = re.sub(r'[^a-z0-9]+', '-', (name or '').strip().lower()).strip('-')
    return slug[:32]


def path_key(path):
    try:
        return os.path.normcase(os.path.abspath(os.fspath(path)))
    except Exception:
        return str(path)


def normalize_server(server: dict | None, index: int = 0):
    server = server if isinstance(server, dict) else {}
    server_id = str(server.get('id') or '').strip() or new_server_id()
    if server_id == SERVER_ALL:
        server_id = new_server_id()
    name = str(server.get('name') or '').strip() or f'服务端 {index + 1}'

    port = server.get('serverPort', '')
    if isinstance(port, str):
        port = port.strip()
        if port.isdigit():
            port = int(port)

    tls = server.get('tlsEnable', True)
    if isinstance(tls, str):
        tls = tls.strip().lower() not in ('false', '0', 'off', 'no')
    else:
        tls = tls is not False

    return {
        'id': server_id,
        'name': name,
        'serverAddr': str(server.get('serverAddr') or '').strip(),
        'serverPort': port,
        'token': str(server.get('token') or ''),
        'tlsEnable': tls,
        'configPath': str(server.get('configPath') or '').strip(),
    }


def normalize_servers(items):
    servers = []
    seen_ids = set()
    for index, item in enumerate(items or []):
        server = normalize_server(item, index)
        while server['id'] in seen_ids:
            server['id'] = new_server_id()
        seen_ids.add(server['id'])
        servers.append(server)
    return servers


def load_saved_server_paths():
    try:
        if not STATE_PATH.exists():
            return {}
        data = json.loads(STATE_PATH.read_text(encoding='utf-8'))
    except Exception:
        return {}
    paths = {}
    for item in data.get('servers') or []:
        if not isinstance(item, dict):
            continue
        server_id = str(item.get('id') or '').strip()
        config_path = str(item.get('configPath') or '').strip()
        if server_id and config_path:
            paths[server_id] = config_path
    return paths


def default_server_config_path(server, index, used):
    if index == 0 and path_key(CONFIG_PATH) not in used:
        return CONFIG_PATH
    slug = server_slug(server.get('name', '')) or server.get('id') or f'server-{index + 1}'
    suffix_text = CONFIG_PATH.suffix or '.toml'
    candidate = CONFIG_PATH.with_name(f'{CONFIG_PATH.stem}-{slug}{suffix_text}')
    suffix = 2
    while path_key(candidate) in used:
        candidate = CONFIG_PATH.with_name(f'{CONFIG_PATH.stem}-{slug}-{suffix}{suffix_text}')
        suffix += 1
    return candidate


def resolve_server_config_paths(servers):
    """Assign every server a distinct config path, preserving saved paths by server id."""
    saved_paths = load_saved_server_paths()
    used = set()
    for index, server in enumerate(servers):
        saved = saved_paths.get(server['id'])
        path = Path(saved) if saved else None
        if path is None or path_key(path) in used:
            path = default_server_config_path(server, index, used)
        server['configPath'] = str(path)
        used.add(path_key(path))
    return servers


def coerce_payload_servers(payload):
    payload = payload if isinstance(payload, dict) else {}
    raw_servers = payload.get('servers')
    if isinstance(raw_servers, list):
        servers = normalize_servers(raw_servers)
    else:
        legacy = payload.get('server') if isinstance(payload.get('server'), dict) else {}
        servers = normalize_servers([{
            **legacy,
            'id': LEGACY_SERVER_ID,
            'name': LEGACY_SERVER_NAME,
            'configPath': str(CONFIG_PATH),
        }])
    return resolve_server_config_paths(servers)


def coerce_payload_proxies(payload, servers):
    payload = payload if isinstance(payload, dict) else {}
    default_id = servers[0]['id'] if servers else SERVER_ALL
    proxies = []
    for raw in payload.get('proxies') or []:
        if not isinstance(raw, dict):
            continue
        if not raw.get('serverId'):
            raw = {**raw, 'serverId': default_id}
        proxies.append(normalize_rule(raw))
    return proxies


def build_server_tomls(servers, proxies):
    normalized = [normalize_rule(p) for p in proxies]
    return {
        server['id']: build_toml(server, [
            p for p in normalized if p['serverId'] in (server['id'], SERVER_ALL)
        ])
        for server in servers
    }


def decorate_servers(servers, proxies):
    normalized = [normalize_rule(p) for p in proxies]
    decorated = []
    for server in servers:
        items = [p for p in normalized if p['serverId'] in (server['id'], SERVER_ALL)]
        raw_path = server.get('configPath') or ''
        exists = False
        updated_at = ''
        if raw_path:
            path = Path(raw_path)
            try:
                exists = path.exists()
                if exists:
                    updated_at = datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')
            except Exception:
                exists = False
        decorated.append({
            **server,
            'configExists': exists,
            'configUpdatedAt': updated_at,
            'ruleCount': len(items),
            'enabledRuleCount': sum(1 for p in items if p['enabled']),
            'allRuleCount': sum(1 for p in items if p['serverId'] == SERVER_ALL),
        })
    return decorated


def parse_config_text(text: str):
    data = tomllib.loads(text)
    server = {
        'serverAddr': data.get('serverAddr', ''),
        'serverPort': data.get('serverPort', ''),
        'token': (data.get('auth.token') if 'auth.token' in data else (data.get('auth', {}) or {}).get('token', '')),
        'tlsEnable': (data.get('transport.tls.enable') if 'transport.tls.enable' in data else (data.get('transport', {}) or {}).get('tls', {}).get('enable', True)),
    }
    proxies = [normalize_rule(p) for p in data.get('proxies', [])]
    return server, proxies


def normalize_settings(settings: dict | None = None):
    if not isinstance(settings, dict):
        settings = {}
    settings = settings or {}
    normalized = dict(DEFAULT_SETTINGS)
    try:
        port_limit = int(settings.get('portLimit', DEFAULT_SETTINGS['portLimit']))
        if port_limit < 1 or port_limit > 65535:
            raise ValueError()
        normalized['portLimit'] = port_limit
    except (TypeError, ValueError):
        normalized['portLimit'] = DEFAULT_SETTINGS['portLimit']
    return normalized


def load_state():
    if STATE_PATH.exists():
        try:
            data = json.loads(STATE_PATH.read_text(encoding='utf-8'))
            settings = normalize_settings(data.get('settings', {}))
            raw_servers = data.get('servers')
            raw_proxies = data.get('proxies', []) or []
            if isinstance(raw_servers, list):
                servers = normalize_servers(raw_servers)
                default_id = servers[0]['id'] if servers else SERVER_ALL
            else:
                legacy_server = data.get('server', {})
                if not isinstance(legacy_server, dict):
                    legacy_server = {}
                servers = normalize_servers([{
                    **legacy_server,
                    'id': LEGACY_SERVER_ID,
                    'name': LEGACY_SERVER_NAME,
                    'configPath': str(CONFIG_PATH),
                }])
                default_id = servers[0]['id']
            proxies = []
            for raw in raw_proxies:
                if not isinstance(raw, dict):
                    continue
                if not raw.get('serverId'):
                    raw = {**raw, 'serverId': default_id}
                proxies.append(normalize_rule(raw))
            resolve_server_config_paths(servers)
            return servers, proxies, settings
        except Exception:
            pass

    text = CONFIG_PATH.read_text(encoding='utf-8') if CONFIG_PATH.exists() else ''
    server, proxies = parse_config_text(text) if text else ({}, [])
    servers = normalize_servers([{
        **(server if isinstance(server, dict) else {}),
        'id': LEGACY_SERVER_ID,
        'name': LEGACY_SERVER_NAME,
        'configPath': str(CONFIG_PATH),
    }])
    for proxy in proxies:
        proxy['serverId'] = servers[0]['id']
    resolve_server_config_paths(servers)
    return servers, proxies, normalize_settings()


def save_state(servers: list, proxies: list, settings: dict | None = None):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'servers': [{
            'id': server.get('id'),
            'name': server.get('name'),
            'serverAddr': server.get('serverAddr'),
            'serverPort': server.get('serverPort'),
            'token': server.get('token'),
            'tlsEnable': bool(server.get('tlsEnable', True)),
            'configPath': server.get('configPath'),
        } for server in servers],
        'proxies': [normalize_rule(p) for p in proxies],
        'settings': normalize_settings(settings),
    }
    STATE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def toml_string(value):
    return json.dumps(str(value), ensure_ascii=False)


def build_toml(server: dict, proxies: list):
    enabled_proxies = [normalize_rule(p) for p in proxies if p.get('enabled', True)]
    lines = [
        f'serverAddr = {toml_string(server.get("serverAddr", ""))}',
        f'serverPort = {int(server["serverPort"])}',
        'auth.method = "token"',
        f'auth.token = {toml_string(server.get("token", ""))}',
        f'transport.tls.enable = {str(bool(server.get("tlsEnable", True))).lower()}',
        ''
    ]
    for p in enabled_proxies:
        lines.append('[[proxies]]')
        lines.append(f'name = {toml_string(p["name"])}')
        lines.append(f'type = {toml_string(p["type"])}')
        lines.append(f'localIP = {toml_string(p["localIP"])}')
        lines.append(f'localPort = {int(p["localPort"])}')
        if p['type'] in ('tcp', 'udp'):
            lines.append(f'remotePort = {int(p["remotePort"])}')
        elif p['type'] in ('http', 'https'):
            domains = ', '.join(toml_string(d) for d in p.get('customDomains', []) if d)
            lines.append(f'customDomains = [{domains}]')
        lines.append('')
    return '\n'.join(lines).strip() + '\n'


def check_tcp(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def validate_payload(servers, proxies):
    errors = []
    warnings = []
    port_checks = []

    servers = normalize_servers(servers or [])
    proxies = [normalize_rule(p) for p in (proxies or [])]

    if not servers:
        if proxies:
            errors.append('至少需要配置一个服务端连接，或先删除全部代理规则')
        else:
            warnings.append('尚未添加服务端连接')
    else:
        seen_server_names = set()
        seen_server_ids = set()
        seen_config_paths = {}
        for index, server in enumerate(servers):
            name = server.get('name') or ''
            label = f'[服务端 {name or index + 1}] '
            if not name:
                errors.append(label + '名称不能为空')
            elif name == '全部服务器':
                errors.append(label + '名称不能使用“全部服务器”')
            elif name in seen_server_names:
                errors.append(label + '名称与其他服务端重复')
            else:
                seen_server_names.add(name)

            server_id = server.get('id')
            if not server_id:
                errors.append(label + '缺少服务端 ID')
            elif server_id in seen_server_ids:
                errors.append(label + '服务端 ID 重复')
            else:
                seen_server_ids.add(server_id)

            if not server.get('serverAddr'):
                errors.append(label + '服务端地址不能为空')
            try:
                port = int(server.get('serverPort'))
                if port < 1 or port > 65535:
                    raise ValueError()
            except (TypeError, ValueError):
                errors.append(label + '服务端端口必须是 1-65535 之间的数字')

            if not server.get('token'):
                errors.append(label + '认证 Token 不能为空')

            config_path = server.get('configPath') or ''
            if not config_path:
                errors.append(label + '配置文件路径不能为空')
            else:
                key = path_key(config_path)
                if key in seen_config_paths:
                    errors.append(label + f'配置文件与 “{seen_config_paths[key]}” 重复')
                else:
                    seen_config_paths[key] = name or f'服务端 {index + 1}'

        # Remote ports only need to be unique inside each server's effective rule set.
        enabled_network_rules = [
            p for p in proxies
            if p['enabled'] and p['type'] in ('tcp', 'udp') and p['remotePort']
        ]
        conflict_keys = set()
        for server in servers:
            seen_ports = {}
            for proxy in enabled_network_rules:
                if proxy['serverId'] not in (server['id'], SERVER_ALL):
                    continue
                key = (proxy['type'], str(proxy['remotePort']))
                other = seen_ports.get(key)
                if not other:
                    seen_ports[key] = proxy
                    continue
                conflict_key = (
                    proxy['type'],
                    str(proxy['remotePort']),
                    tuple(sorted([other['name'], proxy['name']])),
                )
                if conflict_key in conflict_keys:
                    continue
                conflict_keys.add(conflict_key)
                errors.append(
                    f'[{server["name"]}] 远程端口 {proxy["remotePort"]} 与规则 '
                    f'“{other["name"] or "未命名规则"}” 冲突'
                )

    valid_server_ids = {server['id'] for server in servers}
    seen_names = set()
    port_targets = []
    for p in proxies:
        name = p['name']
        label = f'[{name or "未命名规则"}] '
        if not name:
            errors.append(label + '规则名称不能为空')
        elif name in seen_names:
            errors.append(label + '规则名称重复')
        else:
            seen_names.add(name)

        if p['serverId'] != SERVER_ALL and p['serverId'] not in valid_server_ids:
            errors.append(label + '所选服务端不存在，请重新选择')

        if p['type'] not in ('tcp', 'udp', 'http', 'https'):
            errors.append(label + '协议必须是 tcp/udp/http/https')
        if not p['localIP']:
            errors.append(label + '本地地址不能为空')

        local_port = None
        if p['localPort'] not in ('', None):
            try:
                local_port = int(p['localPort'])
                if not 1 <= local_port <= 65535:
                    raise ValueError()
            except (TypeError, ValueError):
                local_port = None
                errors.append(label + '本地端口必须是 1-65535 之间的数字')

        if p['localIP'] and local_port:
            port_targets.append((name or '未命名规则', p['localIP'], local_port))

        if not p['enabled']:
            continue
        if p['localPort'] in ('', None):
            errors.append(label + '本地端口不能为空')
        if p['type'] in ('tcp', 'udp'):
            if not p['remotePort']:
                errors.append(label + 'TCP/UDP 规则必须填写远端端口')
            else:
                try:
                    remote_port = int(p['remotePort'])
                    if not 1 <= remote_port <= 65535:
                        raise ValueError()
                except (TypeError, ValueError):
                    errors.append(label + '远程端口必须是 1-65535 之间的数字')
        if p['type'] in ('http', 'https') and not p['customDomains']:
            errors.append(label + 'HTTP/HTTPS 规则必须至少填写一个域名')

    if port_targets:
        with ThreadPoolExecutor(max_workers=min(8, len(port_targets))) as executor:
            reachable_results = list(executor.map(
                lambda target: check_tcp(target[1], target[2], timeout=0.35),
                port_targets,
            ))
        for (target_name, host, port), reachable in zip(port_targets, reachable_results):
            port_checks.append({'name': target_name, 'host': host, 'port': port, 'reachable': reachable})
            if not reachable:
                warnings.append(f'[{target_name}] 本地端口 {host}:{port} 当前不可达')

    return {'ok': len(errors) == 0, 'errors': errors, 'warnings': warnings, 'portChecks': port_checks}


def run_cmd(args):
    try:
        kwargs = {'capture_output': True, 'text': True, 'timeout': 12}
        if os.name == 'nt':
            kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        p = subprocess.run(args, **kwargs)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except FileNotFoundError:
        return 127, '', f'{args[0]} not found'
    except subprocess.TimeoutExpired:
        return 124, '', f'command timed out: {" ".join(args)}'


def has_command(command: str) -> bool:
    return shutil.which(command) is not None


def read_pid(path: Path):
    try:
        if path.exists():
            return int(path.read_text(encoding='utf-8').strip())
    except Exception:
        pass
    return None


def write_pid(path: Path, pid):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if pid:
            path.write_text(str(pid), encoding='utf-8')
        elif path.exists():
            path.unlink()
    except Exception:
        pass


def process_is_running(pid):
    if not pid:
        return False
    if os.name == 'nt':
        code, out, _ = run_cmd(['tasklist', '/FI', f'PID eq {pid}', '/NH'])
        return code == 0 and str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def windows_service_candidate():
    if WINDOWS_SERVICE_NAME:
        return WINDOWS_SERVICE_NAME
    if SERVICE_NAME and not SERVICE_NAME.endswith('.service'):
        return SERVICE_NAME
    return 'frpc'


def parse_windows_service_status(text: str):
    state = ''
    pid = ''
    match = re.search(r'STATE\s*:\s*\d+\s+(\w+)', text)
    if match:
        state = match.group(1).upper()
    pid_match = re.search(r'PID\s*:\s*(\d+)', text)
    if pid_match:
        pid = pid_match.group(1)
    return state, pid


def get_windows_service_status():
    name = windows_service_candidate()
    code, out, err = run_cmd(['sc.exe', 'queryex', name])
    if code != 0:
        return {
            'installed': False,
            'name': name,
            'message': err or out or f'Windows 服务 {name} 未安装',
        }

    state, pid = parse_windows_service_status(out)
    qc_code, qc_out, _ = run_cmd(['sc.exe', 'qc', name])
    enabled = qc_code == 0 and 'AUTO_START' in qc_out
    return {
        'installed': True,
        'name': name,
        'state': state,
        'pid': pid,
        'active': state == 'RUNNING',
        'enabled': enabled,
        'message': out,
    }


def wait_windows_service_state(name: str, desired: str, timeout: float = 15):
    deadline = time.time() + timeout
    desired = desired.upper()
    while time.time() < deadline:
        status = get_windows_service_status()
        if status.get('installed') and status.get('name') == name and status.get('state') == desired:
            return True
        time.sleep(0.5)
    return False


def restart_windows_service():
    status = get_windows_service_status()
    if not status.get('installed'):
        return False, status.get('message') or 'Windows 服务未安装'

    name = status['name']
    if status.get('active'):
        ok, message = stop_windows_service()
        if not ok:
            return ok, message

    ok, message = start_windows_service()
    if not ok:
        return ok, message
    append_manager_log(f'Windows 服务 {name} 已重启')
    return True, f'{name} 已重启'


def start_windows_service():
    status = get_windows_service_status()
    if not status.get('installed'):
        return False, status.get('message') or 'Windows 服务未安装'

    name = status['name']
    if status.get('active'):
        return True, f'{name} 已在运行'

    start_code, start_out, start_err = run_cmd(['sc.exe', 'start', name])
    if start_code != 0:
        return False, start_err or start_out or f'{name} 启动失败'
    if not wait_windows_service_state(name, 'RUNNING'):
        return False, f'{name} 启动超时'
    append_manager_log(f'Windows 服务 {name} 已启动')
    return True, f'{name} 已启动'


def stop_windows_service():
    status = get_windows_service_status()
    if not status.get('installed'):
        return False, status.get('message') or 'Windows 服务未安装'

    name = status['name']
    if not status.get('active'):
        return True, f'{name} 未运行'

    stop_code, stop_out, stop_err = run_cmd(['sc.exe', 'stop', name])
    if stop_code != 0 and '1062' not in (stop_out + stop_err):
        return False, stop_err or stop_out or f'{name} 停止失败'
    if not wait_windows_service_state(name, 'STOPPED'):
        return False, f'{name} 停止超时'
    append_manager_log(f'Windows 服务 {name} 已停止')
    return True, f'{name} 已停止'


def find_frpc_binary():
    candidates = []
    if FRPC_BIN_PATH:
        candidates.append(Path(FRPC_BIN_PATH))
    candidates.extend([
        ROOT_DIR / '.local' / ('frpc.exe' if os.name == 'nt' else 'frpc'),
        ROOT_DIR / 'bin' / ('frpc.exe' if os.name == 'nt' else 'frpc'),
        ROOT_DIR / ('frpc.exe' if os.name == 'nt' else 'frpc'),
    ])
    for candidate in candidates:
        if candidate.exists():
            return candidate
    found = shutil.which('frpc.exe' if os.name == 'nt' else 'frpc')
    return Path(found) if found else None


def primary_config_path():
    try:
        servers, _, _ = load_state()
    except Exception:
        servers = []
    if servers:
        return Path(servers[0].get('configPath') or CONFIG_PATH)
    return CONFIG_PATH


def systemd_mode():
    return os.name != 'nt' and has_command('systemctl')


def frpc_service_binary():
    if FRPC_BIN_PATH:
        return FRPC_BIN_PATH
    candidates = [
        CONFIG_PATH.parent / 'frpc',
        ROOT_DIR / '.local' / 'frpc',
        ROOT_DIR / 'frpc',
        Path('/usr/local/bin/frpc'),
        Path('/usr/bin/frpc'),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    found = find_frpc_binary()
    return str(found) if found else '/opt/frp/frpc'


def secondary_instance_name(server):
    raw_path = str(server.get('configPath') or '').strip()
    if not raw_path:
        return ''
    config_path = Path(raw_path)
    if path_key(config_path) == path_key(CONFIG_PATH):
        return ''
    if config_path.parent != CONFIG_PATH.parent:
        return ''
    name = config_path.name
    if not name.startswith('frpc-') or not name.endswith('.toml'):
        return ''
    instance = name[5:-5]
    if not instance or '/' in instance or '\\' in instance:
        return ''
    return instance


def secondary_service_names(server):
    instance = secondary_instance_name(server)
    if not instance:
        return {'instance': '', 'service': '', 'path': ''}
    return {
        'instance': instance,
        'service': f'frpc-server@{instance}.service',
        'path': f'frpc-server@{instance}.path',
    }


def ensure_secondary_unit_templates():
    if not systemd_mode():
        return True, '当前不是 systemd 模式，跳过多实例模板'
    binary = frpc_service_binary()
    config_dir = str(CONFIG_PATH.parent)
    systemctl = shutil.which('systemctl') or '/bin/systemctl'

    service_content = textwrap.dedent(f'''\
        [Unit]
        Description=frp client - %i
        After=network-online.target
        Wants=network-online.target

        [Service]
        Type=simple
        WorkingDirectory={config_dir}
        ExecStart={binary} -c {config_dir}/frpc-%i.toml
        Restart=always
        RestartSec=5

        [Install]
        WantedBy=multi-user.target
    ''')
    path_content = textwrap.dedent(f'''\
        [Unit]
        Description=Watch frp client config - %i

        [Path]
        PathModified={config_dir}/frpc-%i.toml
        Unit=frpc-server-reload@%i.service

        [Install]
        WantedBy=multi-user.target
    ''')
    reload_content = textwrap.dedent(f'''\
        [Unit]
        Description=Reload frp client - %i after config change

        [Service]
        Type=oneshot
        ExecStart={systemctl} restart frpc-server@%i.service
    ''')

    changed = False
    for path, content in [
        (SECONDARY_SERVICE_UNIT_PATH, service_content),
        (SECONDARY_PATH_UNIT_PATH, path_content),
        (SECONDARY_RELOAD_UNIT_PATH, reload_content),
    ]:
        try:
            if not path.exists() or path.read_text(encoding='utf-8') != content:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
                changed = True
        except Exception as exc:
            return False, f'写入 {path} 失败：{exc}'

    if changed:
        code, out, err = run_cmd(['systemctl', 'daemon-reload'])
        if code != 0:
            return False, err or out or 'systemctl daemon-reload 失败'
        append_manager_log('已更新 frpc 多实例 systemd 模板')
    return True, 'ok'


def ensure_server_services(servers, old_servers=None):
    """Enable/start one systemd instance per secondary server, stop removed ones."""
    if not systemd_mode():
        return {'ok': True, 'skipped': True, 'errors': [], 'messages': []}

    current = []
    for server in servers or []:
        names = secondary_service_names(server)
        if names['service']:
            current.append((server, names))
    previous = []
    for server in old_servers or []:
        names = secondary_service_names(server)
        if names['service']:
            previous.append((server, names))

    if not current and not previous:
        return {'ok': True, 'skipped': True, 'errors': [], 'messages': []}

    ok, template_message = ensure_secondary_unit_templates()
    if not ok:
        append_manager_log(f'多实例模板初始化失败：{template_message}')
        return {'ok': False, 'skipped': False, 'errors': [template_message], 'messages': []}

    errors = []
    messages = []
    for server, names in current:
        for unit in (names['service'], names['path']):
            code, out, err = run_cmd(['systemctl', 'enable', '--now', unit])
            if code != 0:
                errors.append(f'{unit} 启用失败：{err or out}')
            else:
                messages.append(f'{unit} 已启用')

    current_instances = {names['instance'] for _, names in current}
    for server, names in previous:
        if names['instance'] in current_instances:
            continue
        for unit in (names['service'], names['path']):
            code, out, err = run_cmd(['systemctl', 'disable', '--now', unit])
            if code != 0:
                messages.append(f'{unit} 停用失败：{err or out}')
            else:
                messages.append(f'{unit} 已停用')

    if errors:
        append_manager_log('服务端实例操作失败：' + '；'.join(errors))
    return {'ok': not errors, 'skipped': False, 'errors': errors, 'messages': messages}


def attach_server_service_status(servers):
    if not systemd_mode():
        return servers
    for server in servers:
        if path_key(server.get('configPath') or '') == path_key(CONFIG_PATH):
            service = SERVICE_NAME
        else:
            service = secondary_service_names(server)['service']
        if not service:
            continue
        code, out, err = run_cmd(['systemctl', 'is-active', service])
        server['serviceName'] = service
        server['serviceActive'] = out.strip() == 'active'
    return servers


def start_frpc_process():
    pid = read_pid(FRPC_PROCESS_PID_PATH)
    if process_is_running(pid):
        return True, f'frpc 已在运行，PID {pid}'

    binary = find_frpc_binary()
    if not binary:
        return False, '未找到 frpc 可执行文件，请配置 FRPC_BIN_PATH 或放置 frpc.exe'

    config_path = primary_config_path()
    FRPC_PROCESS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    log = FRPC_PROCESS_LOG_PATH.open('ab')
    try:
        kwargs = {
            'cwd': str(ROOT_DIR),
            'stdout': log,
            'stderr': subprocess.STDOUT,
        }
        if os.name == 'nt':
            kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        process = subprocess.Popen([str(binary), '-c', str(config_path)], **kwargs)
        write_pid(FRPC_PROCESS_PID_PATH, process.pid)
        append_manager_log(f'FRPC 进程已启动，PID {process.pid}，配置 {config_path}')
        return True, f'frpc 已启动，PID {process.pid}'
    except Exception as e:
        return False, f'frpc 启动失败：{e}'


def stop_frpc_process():
    pid = read_pid(FRPC_PROCESS_PID_PATH)
    if not process_is_running(pid):
        write_pid(FRPC_PROCESS_PID_PATH, None)
        return True, 'frpc 未运行'
    if os.name == 'nt':
        run_cmd(['taskkill', '/PID', str(pid), '/T', '/F'])
    else:
        try:
            os.kill(pid, 15)
        except Exception:
            pass
    for _ in range(20):
        if not process_is_running(pid):
            write_pid(FRPC_PROCESS_PID_PATH, None)
            append_manager_log(f'FRPC 进程 {pid} 已停止')
            return True, f'frpc 已停止，PID {pid}'
        time.sleep(0.25)
    return False, f'frpc 停止超时，PID {pid}'


def restart_frpc_process():
    ok, message = stop_frpc_process()
    if not ok:
        return ok, message
    return start_frpc_process()


def start_managed_frpc():
    if os.name == 'nt':
        service_status = get_windows_service_status()
        if service_status.get('installed'):
            ok, message = start_windows_service()
            return ok, message, 'windows-service'
        ok, message = start_frpc_process()
        return ok, message, 'process'

    if has_command('systemctl'):
        code, out, err = run_cmd(['systemctl', 'start', SERVICE_NAME])
        if code != 0:
            return False, err or out or 'frpc.service 启动失败', 'systemd'
        return True, 'frpc.service 已启动', 'systemd'

    ok, message = start_frpc_process()
    return ok, message, 'process'


def stop_managed_frpc():
    if os.name == 'nt':
        service_status = get_windows_service_status()
        if service_status.get('installed'):
            ok, message = stop_windows_service()
            return ok, message, 'windows-service'
        ok, message = stop_frpc_process()
        return ok, message, 'process'

    if has_command('systemctl'):
        code, out, err = run_cmd(['systemctl', 'stop', SERVICE_NAME])
        if code != 0:
            return False, err or out or 'frpc.service 停止失败', 'systemd'
        return True, 'frpc.service 已停止', 'systemd'

    ok, message = stop_frpc_process()
    return ok, message, 'process'


def frpc_process_status():
    pid = read_pid(FRPC_PROCESS_PID_PATH)
    active = process_is_running(pid)
    return {
        'active': active,
        'enabled': False,
        'systemd_available': False,
        'service_mode': 'process',
        'serviceName': 'frpc.exe' if os.name == 'nt' else 'frpc',
        'summary': 'FRPC local process is running' if active else 'FRPC local process is not running',
        'pid': str(pid) if active and pid else '',
        'uptime': format_uptime(datetime.now() - MANAGER_STARTED_AT) if active else '',
        'message': '本地 frpc 进程模式',
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }


def manager_status_payload(message: str = ''):
    with MANAGER_LOCK:
        metrics = dict(MANAGER_METRICS)
    return {
        'active': True,
        'enabled': False,
        'systemd_available': False,
        'service_mode': 'manager',
        'serviceName': 'FRPC Lite Manager',
        'summary': 'FRPC Lite Manager is running in local process mode',
        'pid': str(os.getpid()),
        'uptime': format_uptime(datetime.now() - MANAGER_STARTED_AT),
        'message': message or '当前环境未检测到 systemd，显示本地管理服务状态',
        'requests': metrics['requests'],
        'bytesIn': metrics['bytes_in'],
        'bytesOut': metrics['bytes_out'],
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }


def format_uptime(delta):
    total = max(0, int(delta.total_seconds()))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    if days:
        return f'{days} 天 {hours:02d} 小时 {minutes:02d} 分钟 {seconds:02d} 秒'
    if hours:
        return f'{hours} 小时 {minutes:02d} 分钟 {seconds:02d} 秒'
    return f'{minutes} 分钟 {seconds:02d} 秒'


@APP.before_request
def track_request_metrics():
    with MANAGER_LOCK:
      MANAGER_METRICS['requests'] += 1
      if request.content_length:
          MANAGER_METRICS['bytes_in'] += int(request.content_length)


@APP.after_request
def track_response_metrics(response):
    try:
        size = response.calculate_content_length()
        if size is None:
            size = len(response.get_data())
    except Exception:
        size = 0
    with MANAGER_LOCK:
        MANAGER_METRICS['bytes_out'] += int(size or 0)
    return response


@APP.get('/api/console/status')
def console_status_api():
    with MANAGER_LOCK:
        metrics = dict(MANAGER_METRICS)
    frpc = current_frpc_status()
    return jsonify({
        'ok': True,
        'serviceName': 'FRPC Lite Manager',
        'version': '1.0.0',
        'host': os.environ.get('FRPC_MANAGER_HOST', '0.0.0.0'),
        'port': int(os.environ.get('FRPC_MANAGER_PORT', '9080')),
        'startedAt': MANAGER_STARTED_AT.strftime('%Y-%m-%d %H:%M:%S'),
        'uptime': format_uptime(datetime.now() - MANAGER_STARTED_AT),
        'requests': metrics['requests'],
        'bytesIn': metrics['bytes_in'],
        'bytesOut': metrics['bytes_out'],
        'frpc': frpc,
    })


@APP.post('/api/console/frpc/start')
def console_frpc_start_api():
    ok, message, mode = start_managed_frpc()
    return jsonify({'ok': ok, 'message': message, 'service_mode': mode, 'status': current_frpc_status()}), (200 if ok else 500)


@APP.post('/api/console/frpc/stop')
def console_frpc_stop_api():
    ok, message, mode = stop_managed_frpc()
    return jsonify({'ok': ok, 'message': message, 'service_mode': mode, 'status': current_frpc_status()}), (200 if ok else 500)


def current_frpc_status():
    if os.name == 'nt':
        service_status = get_windows_service_status()
        if service_status.get('installed'):
            return {
                'active': service_status.get('active', False),
                'enabled': service_status.get('enabled', False),
                'service_mode': 'windows-service',
                'serviceName': service_status.get('name'),
                'summary': service_status.get('state') or '',
                'pid': service_status.get('pid') or '',
                'message': service_status.get('message') or '',
            }
        return frpc_process_status()

    if has_command('systemctl'):
        active_code, active_out, active_err = run_cmd(['systemctl', 'is-active', SERVICE_NAME])
        enabled_code, enabled_out, enabled_err = run_cmd(['systemctl', 'is-enabled', SERVICE_NAME])
        return {
            'active': active_out.strip() == 'active',
            'enabled': enabled_out.strip() == 'enabled',
            'service_mode': 'systemd',
            'serviceName': SERVICE_NAME,
            'summary': active_out.strip() or active_err,
            'pid': '',
            'message': enabled_err or active_err,
        }

    return frpc_process_status()


def parse_systemd_status(text):
    info = {'summary': '', 'pid': '', 'uptime': ''}
    for line in text.splitlines():
        stripped = line.strip()
        if 'Active:' in stripped and not info['summary']:
            info['summary'] = stripped
            marker = ' ago'
            if marker in stripped and ';' in stripped:
                after_semicolon = stripped.split(';', 1)[1].strip()
                info['uptime'] = after_semicolon.split(marker, 1)[0].strip()
        elif stripped.startswith('Main PID:'):
            value = stripped.split(':', 1)[1].strip()
            info['pid'] = value.split()[0] if value else ''
    return info


@APP.get('/')
def index():
    return render_template('index.html')


def legacy_server_fields(servers):
    if not servers:
        return {}
    server = servers[0]
    return {
        'serverAddr': server.get('serverAddr', ''),
        'serverPort': server.get('serverPort', ''),
        'token': server.get('token', ''),
        'tlsEnable': server.get('tlsEnable', True),
    }


@APP.get('/api/config')
def get_config():
    servers, proxies, settings = load_state()
    decorated = attach_server_service_status(decorate_servers(servers, proxies))
    text = ''
    if servers:
        try:
            config_path = Path(servers[0].get('configPath') or CONFIG_PATH)
            if config_path.exists():
                text = config_path.read_text(encoding='utf-8')
        except Exception:
            text = ''
    return jsonify({
        'servers': decorated,
        'server': legacy_server_fields(servers),
        'proxies': proxies,
        'settings': settings,
        'toml': text,
    })


@APP.post('/api/build-toml')
def build_toml_api():
    data = request.get_json(force=True) or {}
    servers = coerce_payload_servers(data)
    proxies = coerce_payload_proxies(data, servers)
    try:
        tomls = build_server_tomls(servers, proxies)
        preview_servers = [{
            'id': server['id'],
            'name': server['name'],
            'configPath': server['configPath'],
            'toml': tomls[server['id']],
        } for server in servers]
        return jsonify({
            'ok': True,
            'servers': preview_servers,
            'tomls': tomls,
            'toml': preview_servers[0]['toml'] if preview_servers else '',
        })
    except Exception as e:
        return jsonify({'ok': False, 'message': f'生成失败：{e}'}), 400


@APP.post('/api/validate')
def validate_api():
    data = request.get_json(force=True) or {}
    servers = coerce_payload_servers(data)
    proxies = coerce_payload_proxies(data, servers)
    return jsonify(validate_payload(servers, proxies))


@APP.post('/api/server-test')
def server_test_api():
    data = request.get_json(force=True) or {}
    server = data.get('server') if isinstance(data.get('server'), dict) else data
    server_addr = str(server.get('serverAddr') or '').strip()
    try:
        server_port = int(server.get('serverPort'))
        if server_port < 1 or server_port > 65535:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'reachable': False, 'message': '服务端端口必须是 1-65535 之间的数字'}), 400
    if not server_addr:
        return jsonify({'ok': False, 'reachable': False, 'message': '服务端地址不能为空'}), 400
    started = time.perf_counter()
    reachable = check_tcp(server_addr, server_port, timeout=1.2)
    latency = int(round((time.perf_counter() - started) * 1000))
    return jsonify({
        'ok': True,
        'reachable': reachable,
        'latencyMs': latency if reachable else None,
        'message': f'服务端地址可达（{server_addr}:{server_port}）' if reachable else f'无法连接 {server_addr}:{server_port}',
    })


@APP.post('/api/config')
def save_config_api():
    data = request.get_json(force=True) or {}
    try:
        old_servers, _, _ = load_state()
    except Exception:
        old_servers = []
    servers = coerce_payload_servers(data)
    proxies = coerce_payload_proxies(data, servers)
    raw_settings = data.get('settings', {})
    settings = normalize_settings(raw_settings)
    try:
        requested_port_limit = int((raw_settings if isinstance(raw_settings, dict) else {}).get('portLimit', DEFAULT_SETTINGS['portLimit']))
    except (TypeError, ValueError):
        requested_port_limit = 0
    if requested_port_limit != settings['portLimit']:
        return jsonify({
            'ok': False,
            'message': '端口最大限制数必须是 1-65535 之间的数字'
        }), 400
    result = validate_payload(servers, proxies)
    if result['errors']:
        return jsonify({'ok': False, 'message': result['errors'][0], **result}), 400
    try:
        tomls = build_server_tomls(servers, proxies)
        for server in servers:
            config_path = Path(server['configPath'])
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(tomls[server['id']], encoding='utf-8')
        save_state(servers, proxies, settings)
        service_result = ensure_server_services(servers, old_servers)
        decorated = attach_server_service_status(decorate_servers(servers, proxies))
        append_manager_log(f'配置已保存，服务端 {len(servers)} 个，规则 {len(proxies)} 条')
        if len(servers) > 1:
            message = f'配置已保存，已写入 {len(servers)} 个服务端配置文件'
        elif len(servers) == 1:
            message = '配置已保存'
        else:
            message = '配置已保存（尚未添加服务端连接）'
        if service_result.get('errors'):
            message += '；部分服务端实例操作失败：' + '；'.join(service_result['errors'][:2])
        return jsonify({
            'ok': True,
            'message': message,
            'servers': decorated,
            'server': legacy_server_fields(servers),
            'proxies': proxies,
            'settings': settings,
            'services': service_result,
            'toml': tomls[servers[0]['id']] if servers else '',
            **result,
        })
    except Exception as e:
        return jsonify({'ok': False, 'message': f'保存失败：{e}'}), 500


@APP.post('/api/restart')
def restart_api():
    if os.name == 'nt':
        service_status = get_windows_service_status()
        if service_status.get('installed'):
            ok, message = restart_windows_service()
            if not ok:
                return jsonify({'ok': False, 'message': message, 'service_mode': 'windows-service'}), 500
            return jsonify({'ok': True, 'message': message, 'service_mode': 'windows-service', 'restarted': True})

        if find_frpc_binary():
            ok, message = restart_frpc_process()
            if not ok:
                return jsonify({'ok': False, 'message': message, 'service_mode': 'process'}), 500
            return jsonify({'ok': True, 'message': message, 'service_mode': 'process', 'restarted': True})

        ok, message = schedule_manager_restart()
        return jsonify({'ok': ok, 'message': message, 'service_mode': 'manager', 'restarted': ok, 'restart_target': 'manager' if ok else 'manager'}), (200 if ok else 500)

    if not has_command('systemctl'):
        if find_frpc_binary():
            ok, message = restart_frpc_process()
            if not ok:
                return jsonify({'ok': False, 'message': message, 'service_mode': 'process'}), 500
            return jsonify({'ok': True, 'message': message, 'service_mode': 'process', 'restarted': True})

        ok, message = schedule_manager_restart()
        return jsonify({'ok': ok, 'message': message, 'service_mode': 'manager', 'restarted': ok, 'restart_target': 'manager' if ok else 'manager'}), (200 if ok else 500)

    try:
        servers, _, _ = load_state()
    except Exception:
        servers = []
    service_result = ensure_server_services(servers)
    code, out, err = run_cmd(['systemctl', 'restart', SERVICE_NAME])
    if code != 0:
        return jsonify({'ok': False, 'message': err or out or '重启失败', 'code': code}), 500
    if service_result.get('errors'):
        return jsonify({
            'ok': False,
            'message': '主实例已重启，但部分次要实例启动失败：' + '；'.join(service_result['errors'][:2]),
            'services': service_result,
            'restarted': True,
        }), 500
    return jsonify({'ok': True, 'message': 'frpc 实例已重启', 'services': service_result, 'restarted': True})


@APP.get('/api/status')
def status_api():
    if os.name == 'nt':
        service_status = get_windows_service_status()
        if service_status.get('installed'):
            return jsonify({
                'active': service_status.get('active', False),
                'enabled': service_status.get('enabled', False),
                'systemd_available': False,
                'service_mode': 'windows-service',
                'serviceName': service_status.get('name'),
                'summary': service_status.get('state') or '',
                'pid': service_status.get('pid') or '',
                'uptime': format_uptime(datetime.now() - MANAGER_STARTED_AT) if service_status.get('active', False) else '',
                'message': service_status.get('message') or '',
                'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            })

        if find_frpc_binary() or FRPC_PROCESS_PID_PATH.exists():
            return jsonify(frpc_process_status())

        return jsonify(manager_status_payload('未检测到 Windows 服务或 frpc.exe，当前显示本地管理服务状态'))

    if not has_command('systemctl'):
        if find_frpc_binary() or FRPC_PROCESS_PID_PATH.exists():
            return jsonify(frpc_process_status())
        return jsonify(manager_status_payload())

    active_code, active_out, active_err = run_cmd(['systemctl', 'is-active', SERVICE_NAME])
    enabled_code, enabled_out, enabled_err = run_cmd(['systemctl', 'is-enabled', SERVICE_NAME])
    stat_code, stat_out, stat_err = run_cmd(['systemctl', 'status', SERVICE_NAME, '--no-pager', '--full'])
    systemd_available = all(code != 127 for code in (active_code, enabled_code, stat_code))
    if not systemd_available:
        return jsonify(manager_status_payload(stat_err or active_err or enabled_err))

    status_info = parse_systemd_status(stat_out or stat_err)
    return jsonify({
        'active': active_out.strip() == 'active',
        'enabled': enabled_out.strip() == 'enabled',
        'systemd_available': systemd_available,
        'service_mode': 'systemd',
        'serviceName': SERVICE_NAME,
        'summary': status_info['summary'],
        'pid': status_info['pid'],
        'uptime': status_info['uptime'],
        'message': stat_err or active_err or enabled_err,
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    })


@APP.get('/api/logs')
def logs_api():
    local_logs = build_log_bundle()
    if local_logs.strip():
        return jsonify({'logs': local_logs})

    if has_command('journalctl'):
        _, out, err = run_cmd(['journalctl', '-u', SERVICE_NAME, '--no-pager', '-n', '120'])
        return jsonify({'logs': out or err})

    return jsonify({'logs': '\n'.join([
        '当前环境未找到可读取的本地日志文件。',
        f'管理服务 PID: {os.getpid()}',
        f'启动时间: {MANAGER_STARTED_AT.strftime("%Y-%m-%d %H:%M:%S")}',
        f'配置文件: {CONFIG_PATH}',
        f'状态文件: {STATE_PATH}',
    ])})


if __name__ == '__main__':
    APP.run(
        host=os.environ.get('FRPC_MANAGER_HOST', '0.0.0.0'),
        port=int(os.environ.get('FRPC_MANAGER_PORT', '9080')),
    )
