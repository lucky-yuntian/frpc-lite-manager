from flask import Flask, request, jsonify, render_template_string
import tomllib
import subprocess
from pathlib import Path
from datetime import datetime

APP = Flask(__name__)
CONFIG_PATH = Path('/opt/frp/frpc.toml')
SERVICE_NAME = 'frpc.service'

HTML = '''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>FRP 客户端管理</title>
  <style>
    :root { --bg:#0b1020; --card:#121935; --muted:#93a0c3; --text:#eef2ff; --line:#2a3563; --accent:#4f7cff; --ok:#22c55e; --warn:#f59e0b; --danger:#ef4444; }
    * { box-sizing: border-box; }
    body { margin:0; font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif; background:linear-gradient(180deg,#0a1022,#0e1530); color:var(--text); }
    .wrap { max-width: 1100px; margin: 0 auto; padding: 24px; }
    .hero { display:flex; align-items:center; justify-content:space-between; gap:16px; margin-bottom:20px; }
    .title { font-size: 30px; font-weight: 800; }
    .sub { color: var(--muted); margin-top: 6px; }
    .grid { display:grid; grid-template-columns: 1.2fr 1fr; gap:16px; }
    .card { background: rgba(18,25,53,.95); border:1px solid var(--line); border-radius:18px; padding:18px; box-shadow: 0 10px 30px rgba(0,0,0,.25); }
    .card h2 { margin:0 0 14px; font-size:18px; }
    .row { display:grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap:12px; }
    .row3 { display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:12px; }
    label { display:block; font-size:13px; color:var(--muted); margin-bottom:6px; }
    input, select, textarea { width:100%; background:#0a1126; color:var(--text); border:1px solid var(--line); border-radius:12px; padding:11px 12px; outline:none; }
    textarea { min-height: 220px; resize: vertical; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
    .proxy { border:1px solid var(--line); border-radius:14px; padding:14px; margin-top:12px; background: rgba(10,17,38,.6); }
    .proxy-head { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; }
    .btns { display:flex; flex-wrap:wrap; gap:10px; margin-top:16px; }
    button { border:none; border-radius:12px; padding:10px 14px; cursor:pointer; font-weight:700; }
    .primary { background: var(--accent); color:white; }
    .ghost { background: #1a2347; color: var(--text); border:1px solid var(--line); }
    .danger { background: var(--danger); color:white; }
    .ok { color:#86efac; }
    .warn { color:#fcd34d; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
    .status { display:flex; flex-wrap:wrap; gap:12px; font-size:14px; }
    .pill { padding:8px 12px; border-radius:999px; background:#0a1126; border:1px solid var(--line); }
    .footer-note { margin-top:8px; color:var(--muted); font-size:13px; }
    .logbox { white-space: pre-wrap; line-height:1.45; background:#0a1126; border-radius:12px; border:1px solid var(--line); padding:12px; max-height:360px; overflow:auto; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size:12px; }
    .top-actions { display:flex; gap:10px; flex-wrap:wrap; }
    @media (max-width: 900px) { .grid, .row, .row3 { grid-template-columns: 1fr; } .hero { flex-direction:column; align-items:flex-start; } }
  </style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div>
      <div class="title">FRP 客户端管理</div>
      <div class="sub">只管理本机 frpc，直接读写真实配置：<span class="mono">/opt/frp/frpc.toml</span></div>
    </div>
    <div class="top-actions">
      <button class="ghost" onclick="refreshAll()">刷新状态</button>
      <button class="ghost" onclick="loadConfig()">重载配置</button>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <h2>FRPS 连接</h2>
      <div class="row">
        <div><label>服务端地址</label><input id="serverAddr" /></div>
        <div><label>服务端端口</label><input id="serverPort" type="number" /></div>
      </div>
      <div class="row">
        <div><label>Token</label><input id="token" /></div>
        <div>
          <label>TLS</label>
          <select id="tlsEnable">
            <option value="true">开启</option>
            <option value="false">关闭</option>
          </select>
        </div>
      </div>

      <div style="margin-top:18px;display:flex;justify-content:space-between;align-items:center;">
        <h2 style="margin:0;">转发规则</h2>
        <button class="ghost" onclick="addProxy()">+ 新增规则</button>
      </div>
      <div id="proxies"></div>

      <div class="btns">
        <button class="primary" onclick="saveConfig()">保存配置</button>
        <button class="ghost" onclick="restartService()">保存并重启 frpc</button>
      </div>
      <div class="footer-note">说明：TCP 填远端端口；HTTP/HTTPS 填域名（多个域名可逗号分隔）。</div>
    </div>

    <div>
      <div class="card" style="margin-bottom:16px;">
        <h2>运行状态</h2>
        <div class="status" id="statusPills"></div>
        <div class="footer-note" id="statusHint"></div>
      </div>

      <div class="card" style="margin-bottom:16px;">
        <h2>当前 TOML</h2>
        <textarea id="tomlView" readonly></textarea>
      </div>

      <div class="card">
        <h2>最近日志</h2>
        <div class="logbox" id="logView">加载中...</div>
      </div>
    </div>
  </div>
</div>

<script>
function proxyTemplate(p={}) {
  return `
  <div class="proxy">
    <div class="proxy-head">
      <strong>${p.name || '新规则'}</strong>
      <button class="danger" onclick="this.closest('.proxy').remove()">删除</button>
    </div>
    <div class="row3">
      <div><label>名称</label><input data-k="name" value="${p.name||''}" /></div>
      <div><label>协议</label>
        <select data-k="type">
          <option value="tcp" ${p.type==='tcp'?'selected':''}>tcp</option>
          <option value="http" ${p.type==='http'?'selected':''}>http</option>
          <option value="https" ${p.type==='https'?'selected':''}>https</option>
        </select>
      </div>
      <div><label>本地地址</label><input data-k="localIP" value="${p.localIP||'127.0.0.1'}" /></div>
    </div>
    <div class="row3">
      <div><label>本地端口</label><input data-k="localPort" type="number" value="${p.localPort||''}" /></div>
      <div><label>远端端口（TCP）</label><input data-k="remotePort" type="number" value="${p.remotePort||''}" /></div>
      <div><label>域名（HTTP/HTTPS）</label><input data-k="customDomains" value="${(p.customDomains||[]).join(',')}" /></div>
    </div>
  </div>`;
}

function addProxy(p={}) {
  document.getElementById('proxies').insertAdjacentHTML('beforeend', proxyTemplate(p));
}

async function loadConfig() {
  const res = await fetch('/api/config');
  const data = await res.json();
  document.getElementById('serverAddr').value = data.server.serverAddr || '';
  document.getElementById('serverPort').value = data.server.serverPort || '';
  document.getElementById('token').value = data.server.token || '';
  document.getElementById('tlsEnable').value = String(data.server.tlsEnable);
  document.getElementById('tomlView').value = data.toml || '';
  const wrap = document.getElementById('proxies');
  wrap.innerHTML = '';
  (data.proxies || []).forEach(addProxy);
  if ((data.proxies || []).length === 0) addProxy();
}

function collectConfig() {
  const proxies = [...document.querySelectorAll('.proxy')].map(el => {
    const obj = {};
    el.querySelectorAll('[data-k]').forEach(i => obj[i.dataset.k] = i.value);
    obj.localPort = obj.localPort ? Number(obj.localPort) : null;
    obj.remotePort = obj.remotePort ? Number(obj.remotePort) : null;
    obj.customDomains = obj.customDomains ? obj.customDomains.split(',').map(s=>s.trim()).filter(Boolean) : [];
    return obj;
  }).filter(p => p.name && p.type && p.localIP && p.localPort);
  return {
    server: {
      serverAddr: document.getElementById('serverAddr').value.trim(),
      serverPort: Number(document.getElementById('serverPort').value),
      token: document.getElementById('token').value,
      tlsEnable: document.getElementById('tlsEnable').value === 'true',
    },
    proxies,
  };
}

async function saveConfig() {
  const res = await fetch('/api/config', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collectConfig())});
  const data = await res.json();
  alert(data.message || (data.ok ? '保存成功' : '保存失败'));
  await refreshAll();
}

async function restartService() {
  const cfg = collectConfig();
  let res = await fetch('/api/config', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(cfg)});
  let data = await res.json();
  if (!data.ok) return alert(data.message || '保存失败');
  res = await fetch('/api/restart', {method:'POST'});
  data = await res.json();
  alert(data.message || (data.ok ? '已重启' : '重启失败'));
  await refreshAll();
}

async function loadStatus() {
  const res = await fetch('/api/status');
  const data = await res.json();
  document.getElementById('statusPills').innerHTML = `
    <div class="pill">服务：<strong class="${data.active ? 'ok' : 'warn'}">${data.active ? '运行中' : '未运行'}</strong></div>
    <div class="pill">开机启动：<strong>${data.enabled ? '已启用' : '未启用'}</strong></div>
    <div class="pill">最近更新时间：<strong>${data.checked_at}</strong></div>`;
  document.getElementById('statusHint').textContent = data.summary || '';
}

async function loadLogs() {
  const res = await fetch('/api/logs');
  const data = await res.json();
  document.getElementById('logView').textContent = data.logs || '';
}

async function refreshAll() {
  await Promise.all([loadConfig(), loadStatus(), loadLogs()]);
}

refreshAll();
</script>
</body>
</html>'''


def parse_config_text(text: str):
    data = tomllib.loads(text)
    server = {
        'serverAddr': data.get('serverAddr', ''),
        'serverPort': data.get('serverPort', ''),
        'token': (data.get('auth.token') if 'auth.token' in data else (data.get('auth', {}) or {}).get('token', '')),
        'tlsEnable': (data.get('transport.tls.enable') if 'transport.tls.enable' in data else (data.get('transport', {}) or {}).get('tls', {}).get('enable', True)),
    }
    proxies = []
    for p in data.get('proxies', []):
        proxies.append({
            'name': p.get('name', ''),
            'type': p.get('type', 'tcp'),
            'localIP': p.get('localIP', '127.0.0.1'),
            'localPort': p.get('localPort', ''),
            'remotePort': p.get('remotePort', ''),
            'customDomains': p.get('customDomains', []),
        })
    return server, proxies


def build_toml(server: dict, proxies: list):
    lines = [
        f'serverAddr = "{server["serverAddr"]}"',
        f'serverPort = {int(server["serverPort"])}',
        'auth.method = "token"',
        f'auth.token = "{server["token"]}"',
        f'transport.tls.enable = {str(bool(server.get("tlsEnable", True))).lower()}',
        ''
    ]
    for p in proxies:
        lines.append('[[proxies]]')
        lines.append(f'name = "{p["name"]}"')
        lines.append(f'type = "{p["type"]}"')
        lines.append(f'localIP = "{p["localIP"]}"')
        lines.append(f'localPort = {int(p["localPort"])}')
        if p['type'] == 'tcp':
            lines.append(f'remotePort = {int(p["remotePort"])}')
        elif p['type'] in ('http', 'https'):
            domains = ', '.join(f'"{d}"' for d in p.get('customDomains', []) if d)
            lines.append(f'customDomains = [{domains}]')
        lines.append('')
    return '\n'.join(lines).strip() + '\n'


def run_cmd(args):
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


@APP.get('/')
def index():
    return render_template_string(HTML)


@APP.get('/api/config')
def get_config():
    text = CONFIG_PATH.read_text(encoding='utf-8') if CONFIG_PATH.exists() else ''
    server, proxies = parse_config_text(text) if text else ({}, [])
    return jsonify({'server': server, 'proxies': proxies, 'toml': text})


@APP.post('/api/config')
def save_config_api():
    data = request.get_json(force=True)
    server = data.get('server', {})
    proxies = data.get('proxies', [])
    if not server.get('serverAddr') or not server.get('serverPort') or not server.get('token'):
        return jsonify({'ok': False, 'message': 'FRPS 地址/端口/token 不能为空'}), 400
    try:
        text = build_toml(server, proxies)
        CONFIG_PATH.write_text(text, encoding='utf-8')
        return jsonify({'ok': True, 'message': '配置已保存', 'toml': text})
    except Exception as e:
        return jsonify({'ok': False, 'message': f'保存失败：{e}'}), 500


@APP.post('/api/restart')
def restart_api():
    code, out, err = run_cmd(['systemctl', 'restart', SERVICE_NAME])
    if code != 0:
        return jsonify({'ok': False, 'message': err or out or '重启失败'}), 500
    return jsonify({'ok': True, 'message': 'frpc 已重启'})


@APP.get('/api/status')
def status_api():
    _, active_out, _ = run_cmd(['systemctl', 'is-active', SERVICE_NAME])
    _, enabled_out, _ = run_cmd(['systemctl', 'is-enabled', SERVICE_NAME])
    _, stat_out, stat_err = run_cmd(['systemctl', 'status', SERVICE_NAME, '--no-pager', '--full'])
    summary = ''
    for line in (stat_out or stat_err).splitlines():
        if 'Active:' in line:
            summary = line.strip()
            break
    return jsonify({
        'active': active_out.strip() == 'active',
        'enabled': enabled_out.strip() == 'enabled',
        'summary': summary,
        'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    })


@APP.get('/api/logs')
def logs_api():
    _, out, err = run_cmd(['journalctl', '-u', SERVICE_NAME, '--no-pager', '-n', '80'])
    return jsonify({'logs': out or err})


if __name__ == '__main__':
    APP.run(host='0.0.0.0', port=9080)
