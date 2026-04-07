from flask import Flask, request, jsonify, render_template_string
import json
import tomllib
import subprocess
import socket
from pathlib import Path
from datetime import datetime

APP = Flask(__name__)
CONFIG_PATH = Path('/opt/frp/frpc.toml')
STATE_PATH = Path('/opt/frp/frpc-lite-manager.json')
SERVICE_NAME = 'frpc.service'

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
    return {
        'name': (rule.get('name') or '').strip(),
        'type': rule.get('type') or 'tcp',
        'localIP': (rule.get('localIP') or '127.0.0.1').strip(),
        'localPort': rule.get('localPort') or '',
        'remotePort': rule.get('remotePort') or '',
        'customDomains': list(rule.get('customDomains') or []),
        'enabled': rule.get('enabled', True) is not False,
        'group': (rule.get('group') or '').strip(),
        'tags': list(rule.get('tags') or []),
    }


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


def load_state():
    if STATE_PATH.exists():
        try:
            data = json.loads(STATE_PATH.read_text(encoding='utf-8'))
            server = data.get('server', {})
            proxies = [normalize_rule(p) for p in data.get('proxies', [])]
            return server, proxies
        except Exception:
            pass
    text = CONFIG_PATH.read_text(encoding='utf-8') if CONFIG_PATH.exists() else ''
    server, proxies = parse_config_text(text) if text else ({}, [])
    return server, proxies


def save_state(server: dict, proxies: list):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {'server': server, 'proxies': [normalize_rule(p) for p in proxies]}
    STATE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def build_toml(server: dict, proxies: list):
    enabled_proxies = [normalize_rule(p) for p in proxies if p.get('enabled', True)]
    lines = [
        f'serverAddr = "{server["serverAddr"]}"',
        f'serverPort = {int(server["serverPort"])}',
        'auth.method = "token"',
        f'auth.token = "{server["token"]}"',
        f'transport.tls.enable = {str(bool(server.get("tlsEnable", True))).lower()}',
        ''
    ]
    for p in enabled_proxies:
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


def check_tcp(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def validate_payload(server: dict, proxies: list):
    errors = []
    warnings = []
    port_checks = []

    if not server.get('serverAddr'):
        errors.append('FRPS 服务端地址不能为空')
    if not server.get('serverPort'):
        errors.append('FRPS 服务端端口不能为空')
    if not server.get('token'):
        errors.append('FRPS token 不能为空')

    seen_names = set()
    for p in [normalize_rule(x) for x in proxies]:
        name = p['name']
        label = f'[{name or "未命名规则"}] '
        if not name:
            errors.append(label + '规则名称不能为空')
        elif name in seen_names:
            errors.append(label + '规则名称重复')
        else:
            seen_names.add(name)

        if p['type'] not in ('tcp', 'http', 'https'):
            errors.append(label + '协议必须是 tcp/http/https')
        if not p['localIP']:
            errors.append(label + '本地地址不能为空')

        if p['localIP'] and p['localPort']:
            reachable = check_tcp(p['localIP'], int(p['localPort']), timeout=0.35)
            port_checks.append({'name': name or '未命名规则', 'host': p['localIP'], 'port': p['localPort'], 'reachable': reachable})
            if not reachable:
                warnings.append(label + f'本地端口 {p["localIP"]}:{p["localPort"]} 当前不可达')

        if not p['enabled']:
            continue
        if not p['localPort']:
            errors.append(label + '本地端口不能为空')
        if p['type'] == 'tcp' and not p['remotePort']:
            errors.append(label + 'TCP 规则必须填写远端端口')
        if p['type'] in ('http', 'https') and not p['customDomains']:
            errors.append(label + 'HTTP/HTTPS 规则必须至少填写一个域名')

    return {'ok': len(errors) == 0, 'errors': errors, 'warnings': warnings, 'portChecks': port_checks}


def run_cmd(args):
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


@APP.get('/')
def index():
    return render_template_string(HTML)


@APP.get('/api/config')
def get_config():
    server, proxies = load_state()
    text = CONFIG_PATH.read_text(encoding='utf-8') if CONFIG_PATH.exists() else ''
    return jsonify({'server': server, 'proxies': proxies, 'toml': text})


@APP.post('/api/build-toml')
def build_toml_api():
    data = request.get_json(force=True)
    server = data.get('server', {})
    proxies = data.get('proxies', [])
    try:
        text = build_toml(server, proxies)
        return jsonify({'ok': True, 'toml': text})
    except Exception as e:
        return jsonify({'ok': False, 'message': f'生成失败：{e}'}), 400


@APP.post('/api/validate')
def validate_api():
    data = request.get_json(force=True)
    return jsonify(validate_payload(data.get('server', {}), data.get('proxies', [])))


@APP.post('/api/config')
def save_config_api():
    data = request.get_json(force=True)
    server = data.get('server', {})
    proxies = data.get('proxies', [])
    result = validate_payload(server, proxies)
    if result['errors']:
        return jsonify({'ok': False, 'message': '配置校验未通过', **result}), 400
    try:
        text = build_toml(server, proxies)
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(text, encoding='utf-8')
        save_state(server, proxies)
        return jsonify({'ok': True, 'message': '配置已保存', 'toml': text, **result})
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
    return jsonify({'active': active_out.strip() == 'active', 'enabled': enabled_out.strip() == 'enabled', 'summary': summary, 'checked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})


@APP.get('/api/logs')
def logs_api():
    _, out, err = run_cmd(['journalctl', '-u', SERVICE_NAME, '--no-pager', '-n', '120'])
    return jsonify({'logs': out or err})


if __name__ == '__main__':
    APP.run(host='0.0.0.0', port=9080)
