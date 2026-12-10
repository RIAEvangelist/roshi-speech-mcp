"""Local trigger daemon: HTTPS/HTTP API at https://roshi.speech.local (including OpenAI /v1/audio/speech), drop-folder inbox watcher, and shared warm playback queue."""

from __future__ import annotations

import json
import mimetypes
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .audio_out import save_audio_file
from .config import ConfigStore, _atomic_write_json, get_inbox_dir
from .desktop_app import (
    APP_CANONICAL_URL,
    APP_NAME,
    SERVICE_WORKER_JS,
    build_manifest_json,
    dismiss_app_install_prompt,
    get_app_status,
    install_local_desktop_app,
    open_dashboard_window,
    render_app_install_widget,
)
from .engines import SpeechService
from .hosting import (
    get_effective_bearer_token,
    get_hosting_info,
    handle_hosting_action,
    is_loopback_request,
    load_hosting_config,
    reveal_bearer_token,
    set_hosting_mode,
    verify_bearer_token,
)
from .roshi_ecosystem import SPEECH_DAEMON_URL, get_local_opener

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

SPEECH_DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#08101c" />
  <title>Roshi's Speech MCP — Voice Status &amp; Hosting Dashboard</title>
  <link rel="icon" type="image/png" href="/assets/logo.png" />
  <link rel="manifest" href="/manifest.webmanifest" />
  <style>
    :root {
      --bg: #08101c;
      --panel: #0f1b2e;
      --panel2: #16243a;
      --border: #253650;
      --gold: #d4a853;
      --gold-bright: #f2cc7c;
      --gold-soft: rgba(212, 168, 83, 0.16);
      --cyan: #38bdf8;
      --cyan-soft: rgba(56, 189, 248, 0.15);
      --ok: #34d399;
      --ok-soft: rgba(52, 211, 153, 0.14);
      --warn: #f59e0b;
      --danger: #f87171;
      --danger-soft: rgba(248, 113, 113, 0.14);
      --text: #e6eef8;
      --muted: #93a4bc;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      --sans: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: var(--sans); color: var(--text); min-height: 100vh;
      background:
        radial-gradient(circle at 14% 0%, rgba(56, 189, 248, 0.12), transparent 36rem),
        radial-gradient(circle at 88% 8%, rgba(212, 168, 83, 0.12), transparent 34rem),
        var(--bg);
    }
    a { color: var(--cyan); text-decoration: none; }
    a:hover { text-decoration: underline; }
    header {
      position: sticky; top: 0; z-index: 20; backdrop-filter: blur(10px);
      background: rgba(8, 16, 28, 0.92); border-bottom: 1px solid var(--border);
      padding: 12px 24px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    }
    .brand { display: flex; align-items: center; gap: 12px; }
    .brand img { width: 38px; height: 38px; object-fit: contain; }
    .brand h1 { margin: 0; font-size: 17px; color: var(--gold-bright); }
    .brand small { display: block; font-size: 11.5px; color: var(--muted); }
    .actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .wrap { max-width: 1160px; margin: 0 auto; padding: 20px 24px 56px; }
    .btn, button {
      background: var(--panel2); color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 7px 13px; font-size: 13px; font-weight: 600; cursor: pointer;
      font-family: inherit; transition: all 0.15s ease;
    }
    .btn:hover, button:hover { border-color: var(--cyan); background: #1c2e4a; }
    .btn-gold { background: linear-gradient(135deg, #d4a853, #b5842e); color: #08101c; border-color: #f0d08a; }
    .btn-gold:hover { background: linear-gradient(135deg, #ecc36d, #c69238); color: #08101c; }
    .btn-cyan { background: var(--cyan-soft); color: var(--cyan); border-color: rgba(56, 189, 248, 0.4); }
    .btn-danger { background: var(--danger-soft); color: var(--danger); border-color: rgba(248, 113, 113, 0.4); }
    .badge {
      display: inline-flex; align-items: center; gap: 5px; padding: 3px 10px;
      border-radius: 999px; font-size: 11.5px; font-weight: 700;
      border: 1px solid var(--border); background: rgba(255,255,255,0.04); color: var(--muted);
    }
    .badge-ok { color: var(--ok); border-color: rgba(52, 211, 153, 0.4); background: var(--ok-soft); }
    .badge-cyan { color: var(--cyan); border-color: rgba(56, 189, 248, 0.4); background: var(--cyan-soft); }
    .badge-gold { color: var(--gold-bright); border-color: rgba(212, 168, 83, 0.45); background: var(--gold-soft); }
    .badge-danger { color: var(--danger); border-color: rgba(248, 113, 113, 0.4); background: var(--danger-soft); }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .kpi { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
    .kpi .label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }
    .kpi .val { font-size: 20px; font-weight: 800; margin-top: 4px; color: var(--gold-bright); }
    .card {
      background: linear-gradient(135deg, rgba(15, 27, 46, 0.96), rgba(19, 34, 58, 0.94));
      border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px; margin-bottom: 18px;
    }
    .card.intranet-on { border-color: rgba(56, 189, 248, 0.55); box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.16); }
    .card-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
    .card-title { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .card-title h2 { margin: 0; font-size: 16px; color: var(--gold-bright); }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 12px; margin-top: 12px; }
    .box {
      background: rgba(8, 16, 28, 0.72); border: 1px solid var(--border); border-radius: 10px;
      padding: 12px 14px; font-size: 13px;
    }
    .box strong {
      display: block; font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em;
      color: var(--cyan); margin-bottom: 6px;
    }
    pre {
      margin: 0; background: #060c16; border: 1px solid var(--border); border-radius: 8px;
      padding: 10px; font-family: var(--mono); font-size: 11.5px; color: #c7ebff; overflow-x: auto;
    }
    code { font-family: var(--mono); font-size: 12px; color: var(--cyan); }
    .urls { display: flex; flex-direction: column; gap: 5px; font-family: var(--mono); font-size: 12px; }
    .muted { color: var(--muted); }
    .hidden { display: none !important; }
    .toast {
      position: fixed; bottom: 20px; right: 20px; z-index: 60;
      background: var(--panel2); border: 1px solid var(--gold); color: var(--text);
      padding: 10px 15px; border-radius: 10px; font-size: 13px; display: none;
    }
    .toast.show { display: block; }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <img src="/assets/logo.png" alt="Roshi Speech MCP" onerror="this.style.display='none'" />
      <div>
        <h1>Roshi's Speech MCP</h1>
        <small>https://roshi.speech.local/ &bull; Local Neural Speech, Chimes &amp; OpenAI-Compatible TTS</small>
      </div>
    </div>
    <div class="actions">
      <span id="header-hosting-badge" class="badge badge-ok">LOCAL ONLY</span>
      <button class="btn-cyan" onclick="testChime()">Test Chime</button>
      <button class="btn-gold" onclick="loadAll()">Refresh</button>
    </div>
  </header>

  <main class="wrap">
    <section class="kpis" id="voice-kpis"></section>

    <section class="card" id="hosting-card">
      <div class="card-head">
        <div class="card-title">
          <h2>Hosting &amp; Intranet (LAN) Access</h2>
          <span id="hosting-mode-badge" class="badge badge-ok">LOCAL ONLY</span>
          <span id="hosting-auth-badge" class="badge">Local Loopback Only</span>
          <span id="hosting-sm-badge" class="badge">Server Manager: Standalone</span>
        </div>
        <div class="actions">
          <button id="btn-hosting-toggle" class="btn-gold" onclick="toggleHostingMode()">Enable Intranet (LAN)</button>
          <button onclick="rotateHostingToken()">Rotate Token</button>
          <button onclick="revealHostingToken()">Reveal Token</button>
        </div>
      </div>
      <div id="hosting-summary" class="muted" style="font-size:13px;">Loading hosting status...</div>
      <div class="grid">
        <div class="box">
          <strong>Canonical &amp; LAN URLs</strong>
          <div class="urls" id="hosting-urls"><a href="https://roshi.speech.local/">https://roshi.speech.local/</a></div>
        </div>
        <div class="box">
          <strong>Authentication &amp; Token</strong>
          <div id="hosting-token-info" class="muted">Not configured yet</div>
          <div id="hosting-token-revealed" class="hidden" style="margin-top:8px;"></div>
        </div>
        <div class="box">
          <strong>Multi-Device Connect (Speak &amp; OpenAI TTS)</strong>
          <pre id="hosting-connect-cmd"></pre>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <div class="card-title">
          <h2>Voice Engine &amp; Queue Status</h2>
          <span id="voice-mute-badge" class="badge badge-ok">Active</span>
        </div>
      </div>
      <div class="grid">
        <div class="box">
          <strong>Active Voice Defaults</strong>
          <div id="voice-defaults" class="muted">Loading...</div>
        </div>
        <div class="box">
          <strong>Warm Engines &amp; Playback Queue</strong>
          <div id="voice-engines" class="muted">Loading...</div>
        </div>
        <div class="box">
          <strong>OpenAI-Compatible TTS Endpoint</strong>
          <pre id="openai-tts-cmd"></pre>
        </div>
      </div>
    </section>
  </main>

  <div class="toast" id="toast"></div>

  <script>
    let STATE = { status: null, hosting: null };
    function esc(s) {
      return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }
    function showToast(msg) {
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.classList.add('show');
      clearTimeout(el._t);
      el._t = setTimeout(() => el.classList.remove('show'), 3600);
    }
    async function api(path, method = 'GET', body = null) {
      const opts = { method, headers: {} };
      if (body !== null) {
        opts.headers['Content-Type'] = 'application/json';
        opts.body = JSON.stringify(body);
      }
      const res = await fetch(path, opts);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Request failed');
      return data;
    }
    function renderVoiceStatus() {
      const st = STATE.status;
      if (!st) return;
      const cfg = st.settings || {};
      const pb = st.playback || {};
      document.getElementById('voice-kpis').innerHTML = `
        <div class="kpi"><div class="label">Default Profile</div><div class="val">${esc(cfg.default_profile || 'fast')}</div></div>
        <div class="kpi"><div class="label">Default Voice</div><div class="val">${esc(cfg.default_voice || 'af_heart')}</div></div>
        <div class="kpi"><div class="label">Kokoro / Qwen</div><div class="val">${st.kokoro_warm ? 'Warm' : 'Idle'} / ${st.qwen_warm ? 'Warm' : 'Idle'}</div></div>
        <div class="kpi"><div class="label">Queue / Inbox</div><div class="val">${esc(pb.queued ?? 0)} / ${esc(st.inbox_processed ?? 0)}</div></div>
      `;
      const mb = document.getElementById('voice-mute-badge');
      if (cfg.muted) {
        mb.className = 'badge badge-danger';
        mb.textContent = 'Muted';
      } else if (st.in_quiet_hours_now) {
        mb.className = 'badge badge-gold';
        mb.textContent = 'Quiet Hours';
      } else {
        mb.className = 'badge badge-ok';
        mb.textContent = 'Ready to Speak';
      }
      document.getElementById('voice-defaults').innerHTML = `
        Profile: <code>${esc(cfg.default_profile)}</code><br/>
        Kokoro voice: <code>${esc(cfg.default_voice)}</code> (speed ${esc(cfg.default_speed)})<br/>
        Qwen3 quality voice: <code>${esc(cfg.default_quality_voice)}</code> (${esc(cfg.default_quality_model)})<br/>
        Quiet hours: <code>${esc(cfg.quiet_hours || 'disabled')}</code>
      `;
      document.getElementById('voice-engines').innerHTML = `
        Uptime: <code>${esc(st.uptime_seconds)}s</code><br/>
        Playing: <code>${pb.playing ? 'yes' : 'no'}</code> &bull; Queued: <code>${esc(pb.queued ?? 0)}</code><br/>
        Saved voice profiles: <code>${esc(st.profile_count ?? 0)}</code><br/>
        Inbox dir: <code>${esc(st.watch_dir || '')}</code>
      `;
    }
    function renderHosting() {
      const h = STATE.hosting;
      if (!h) return;
      const isLan = Boolean(h.intranet_enabled);
      const card = document.getElementById('hosting-card');
      const badge = document.getElementById('hosting-mode-badge');
      const headerBadge = document.getElementById('header-hosting-badge');
      const authBadge = document.getElementById('hosting-auth-badge');
      const smBadge = document.getElementById('hosting-sm-badge');
      const toggleBtn = document.getElementById('btn-hosting-toggle');

      card.classList.toggle('intranet-on', isLan);
      const label = isLan ? 'INTRANET (LAN)' : 'LOCAL ONLY';
      const cls = isLan ? 'badge badge-cyan' : 'badge badge-ok';
      badge.className = cls; badge.textContent = label;
      if (headerBadge) { headerBadge.className = cls; headerBadge.textContent = label; }
      authBadge.className = h.auth_required ? 'badge badge-gold' : 'badge';
      authBadge.textContent = h.auth_required
        ? `Bearer Auth Required${h.token_preview ? ' · ' + h.token_preview : ''}`
        : (h.token_configured ? `Token Ready (${h.token_preview})` : 'Local Loopback Only');
      smBadge.className = h.server_manager_synced ? 'badge badge-ok' : 'badge';
      smBadge.textContent = h.server_manager_synced ? 'Server Manager: Synced' : 'Server Manager: Standalone';
      toggleBtn.textContent = isLan ? 'Switch to Local Only' : 'Enable Intranet (LAN)';
      toggleBtn.className = isLan ? 'btn-danger' : 'btn-gold';

      const ci = h.connect_instructions || {};
      document.getElementById('hosting-summary').textContent = ci.summary || '';
      const urls = isLan && (h.intranet_urls || []).length ? h.intranet_urls : [h.canonical_url || 'https://roshi.speech.local/'];
      document.getElementById('hosting-urls').innerHTML = urls.map(u => `<a href="${esc(u)}" target="_blank">${esc(u)}</a>`).join('');
      document.getElementById('hosting-token-info').innerHTML = h.token_configured
        ? `Token preview: <code>${esc(h.token_preview)}</code><br/><span class="muted">Header: <code>${esc(ci.auth_header || 'Authorization: Bearer <YOUR_BEARER_TOKEN>')}</code></span>`
        : 'No LAN token generated yet. Enabling Intranet (LAN) auto-generates a secure <code>rsh_...</code> Bearer token.';
      document.getElementById('hosting-connect-cmd').textContent = ci.curl_example || '';
      document.getElementById('openai-tts-cmd').textContent = ci.openai_tts_example || '';
    }
    async function toggleHostingMode() {
      const isLan = Boolean(STATE.hosting && STATE.hosting.intranet_enabled);
      const action = isLan ? 'disable_intranet' : 'enable_intranet';
      try {
        STATE.hosting = await api('/api/v1/hosting', 'POST', { action, require_auth: true });
        document.getElementById('hosting-token-revealed').classList.add('hidden');
        renderHosting();
        showToast(STATE.hosting.intranet_enabled ? 'Intranet (LAN) access enabled with Bearer auth.' : 'Switched back to Local-Only mode.');
      } catch (e) {
        showToast('Hosting update error: ' + e.message);
      }
    }
    async function rotateHostingToken() {
      try {
        STATE.hosting = await api('/api/v1/hosting', 'POST', { action: 'rotate_token' });
        document.getElementById('hosting-token-revealed').classList.add('hidden');
        renderHosting();
        showToast('Rotated LAN Bearer token (' + (STATE.hosting.token_preview || 'updated') + ').');
      } catch (e) {
        showToast('Rotate token error: ' + e.message);
      }
    }
    async function revealHostingToken() {
      try {
        const res = await api('/api/v1/hosting', 'POST', { action: 'reveal_token' });
        const el = document.getElementById('hosting-token-revealed');
        el.innerHTML = res.bearer_token
          ? `<code style="color:var(--gold-bright);word-break:break-all;">Bearer ${esc(res.bearer_token)}</code>`
          : '<span class="muted">No token generated yet — enable Intranet or click Rotate Token.</span>';
        el.classList.remove('hidden');
      } catch (e) {
        showToast('Reveal token blocked: ' + e.message);
      }
    }
    async function testChime() {
      try {
        await api('/chime', 'POST', { chime: 'ping' });
        showToast('Played ping chime.');
      } catch (e) {
        showToast('Chime error: ' + e.message);
      }
    }
    async function loadAll() {
      try {
        const [st, hosting] = await Promise.all([
          api('/api/v1/status'),
          api('/api/v1/hosting'),
        ]);
        STATE.status = st;
        STATE.hosting = hosting;
        renderVoiceStatus();
        renderHosting();
      } catch (e) {
        showToast('Load error: ' + e.message);
      }
    }
    loadAll();
  </script>
""" + render_app_install_widget(APP_NAME, APP_CANONICAL_URL) + """</body>
</html>
"""


def _daemon_candidate_urls(host: str, port: int, endpoint: str) -> list[str]:
    """Prefer canonical https://roshi.speech.local for standard default port, with silent loopback fallback."""
    if port == 8765 and host in ("127.0.0.1", "localhost", "::1"):
        return [f"{SPEECH_DAEMON_URL}{endpoint}", f"http://{host}:{port}{endpoint}"]
    return [f"http://{host}:{port}{endpoint}"]


def _read_daemon_info(config: ConfigStore) -> dict[str, Any] | None:
    if not config.daemon_info_path.exists():
        return None
    try:
        data = json.loads(config.daemon_info_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def daemon_health(config: ConfigStore | None = None, *, timeout: float = 0.75) -> dict[str, Any] | None:
    """Ping the running local speech daemon if reachable; return health dict or None."""
    cfg = config or ConfigStore()
    info = _read_daemon_info(cfg)
    settings = cfg.load_settings()
    host = (info or {}).get("host") or settings.daemon_host or "127.0.0.1"
    port = int((info or {}).get("port") or settings.daemon_port or 8765)
    opener = get_local_opener()
    for url in _daemon_candidate_urls(host, port, "/health"):
        try:
            with opener.open(url, timeout=timeout) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    data["url"] = SPEECH_DAEMON_URL
                    data.setdefault("local_hostname", "roshi.speech.local")
                    return data
        except Exception:
            continue
    return None


def try_dispatch_to_daemon(
    endpoint: str,
    payload: dict[str, Any],
    *,
    config: ConfigStore | None = None,
    timeout: float = 15.0,
) -> dict[str, Any] | None:
    """Forward a JSON request to the warm running daemon if alive; return None if daemon is offline."""
    cfg = config or ConfigStore()
    info = _read_daemon_info(cfg)
    settings = cfg.load_settings()
    host = (info or {}).get("host") or settings.daemon_host or "127.0.0.1"
    port = int((info or {}).get("port") or settings.daemon_port or 8765)
    token = (info or {}).get("token") or settings.daemon_token or ""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    opener = get_local_opener()
    for url in _daemon_candidate_urls(host, port, endpoint):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with opener.open(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, dict):
                    data["via_daemon"] = True
                return data
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            continue
    return None


def start_daemon_background(
    *,
    host: str | None = None,
    port: int | None = None,
    watch_dir: str | None = None,
    require_auth: bool = False,
    config: ConfigStore | None = None,
) -> dict[str, Any]:
    """Start the local speech trigger daemon as a detached background process."""
    cfg = config or ConfigStore()
    existing = daemon_health(cfg)
    if existing is not None:
        return {"status": "already_running", "daemon": existing}

    settings = cfg.load_settings()
    eff_host = host or settings.daemon_host or "127.0.0.1"
    eff_port = int(port or settings.daemon_port or 8765)
    eff_watch = watch_dir or str(get_inbox_dir())

    env = dict(os.environ)
    repo_root = str(Path(__file__).resolve().parent.parent)
    existing_pp = env.get("PYTHONPATH", "")
    if repo_root not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = repo_root + (os.pathsep + existing_pp if existing_pp else "")

    launch_py = sys.executable
    try:
        from .process_identity import ensure_branded_launcher

        venv_dir = Path(sys.executable).resolve().parent.parent
        if not (venv_dir / "pyvenv.cfg").exists():
            cand = Path.home() / ".cache" / "roshi-speech-mcp" / "venv"
            if (cand / "pyvenv.cfg").exists():
                venv_dir = cand
        logo_png = Path(repo_root) / "assets" / "logo.png"
        branded_exe, extra_env = ensure_branded_launcher(
            plugin_id="roshi-speech-mcp",
            display_name="Roshi's Speech MCP",
            venv_dir=venv_dir,
            logo_png_path=logo_png if logo_png.exists() else None,
        )
        if branded_exe.exists():
            launch_py = str(branded_exe)
            env.update(extra_env)
    except Exception:
        pass

    cmd = [
        launch_py,
        "-m",
        "speech_mcp.cli",
        "serve",
        "--host",
        eff_host,
        "--port",
        str(eff_port),
        "--watch-dir",
        eff_watch,
    ]
    if require_auth:
        cmd.append("--require-auth")

    log_path = cfg.config_dir / "daemon.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("a", encoding="utf-8")

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": log_file,
        "stderr": log_file,
        "env": env,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    log_file.close()

    # Wait up to 8 seconds for /health
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        health = daemon_health(cfg, timeout=0.5)
        if health is not None:
            return {"status": "started", "pid": proc.pid, "log_path": str(log_path), "daemon": health}
        if proc.poll() is not None:
            break
        time.sleep(0.25)

    return {
        "status": "failed_to_start",
        "pid": proc.pid,
        "returncode": proc.poll(),
        "log_path": str(log_path),
    }


def stop_daemon(config: ConfigStore | None = None) -> dict[str, Any]:
    """Gracefully stop the running local speech trigger daemon."""
    cfg = config or ConfigStore()
    res = try_dispatch_to_daemon("/shutdown", {}, config=cfg, timeout=3.0)
    if res is not None:
        return {"status": "stopped", "method": "http", "response": res}

    info = _read_daemon_info(cfg)
    pid = (info or {}).get("pid")
    if pid:
        try:
            os.kill(int(pid), signal.SIGTERM)
            cfg.daemon_info_path.unlink(missing_ok=True)
            return {"status": "stopped", "method": "signal", "pid": pid}
        except Exception as exc:
            cfg.daemon_info_path.unlink(missing_ok=True)
            return {"status": "not_running", "stale_pid": pid, "detail": str(exc)}
    return {"status": "not_running"}


class _InboxWatcher:
    """Watches a local inbox folder for .txt or .json trigger files."""

    def __init__(self, watch_dir: Path, service: SpeechService) -> None:
        self.watch_dir = watch_dir
        self.processed_dir = watch_dir / "processed"
        self.service = service
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.processed_count = 0

    def start(self) -> None:
        self.watch_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._loop, name="roshi-speech-inbox", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _archive(self, path: Path) -> None:
        dst = self.processed_dir / f"{int(time.time())}-{path.name}"
        try:
            shutil.move(str(path), str(dst))
        except Exception:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        # Keep only the 50 most recent archived trigger files
        try:
            archived = sorted(self.processed_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in archived[50:]:
                old.unlink(missing_ok=True)
        except Exception:
            pass

    def _process_file(self, path: Path) -> None:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            return
        if not raw:
            self._archive(path)
            return
        try:
            if path.suffix.lower() == ".json":
                payload = json.loads(raw)
                action = str(payload.get("action") or "speak").lower()
                if action == "notify":
                    self.service.notify(
                        event_type=payload.get("event_type") or payload.get("event") or "attention",
                        message=payload.get("message") or payload.get("text") or "",
                        title=payload.get("title") or "",
                        profile=payload.get("profile"),
                        voice_profile=payload.get("voice_profile"),
                        voice=payload.get("voice"),
                        chime=payload.get("chime"),
                        priority=payload.get("priority"),
                        interrupt=bool(payload.get("interrupt", False)),
                        chime_only=bool(payload.get("chime_only", False)),
                    )
                elif action == "chime":
                    self.service.play_audio_or_chime(chime=payload.get("chime") or "attention")
                elif action == "play":
                    self.service.play_audio_or_chime(
                        audio_path=payload.get("audio_path"),
                        chime=payload.get("chime"),
                        interrupt=bool(payload.get("interrupt", False)),
                    )
                elif action == "stop":
                    self.service.player.stop(clear_queue=True)
                else:
                    self.service.speak(
                        text=payload.get("text") or payload.get("message") or "",
                        profile=payload.get("profile"),
                        voice_profile=payload.get("voice_profile"),
                        voice=payload.get("voice"),
                        speed=payload.get("speed"),
                        language=payload.get("language"),
                        instruct=payload.get("instruct"),
                        chime=payload.get("chime"),
                        priority=payload.get("priority") or "normal",
                        interrupt=bool(payload.get("interrupt", False)),
                    )
            else:
                self.service.speak(text=raw)
            self.processed_count += 1
        except Exception as exc:
            sys.stderr.write(f"[roshi-speech-daemon] Inbox error for {path.name}: {exc}\n")
            sys.stderr.flush()
        finally:
            self._archive(path)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                for p in sorted(self.watch_dir.iterdir()):
                    if p.is_file() and p.suffix.lower() in (".txt", ".json") and not p.name.startswith("."):
                        self._process_file(p)
            except Exception:
                pass
            self._stop.wait(0.5)


class SpeechTriggerDaemon:
    """Local HTTPS/HTTP (https://roshi.speech.local) + OpenAI-compatible TTS + drop-folder daemon sharing one warm SpeechService."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        watch_dir: Path | None = None,
        require_auth: bool = False,
        service: SpeechService | None = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.service = service or SpeechService()
        self.config = self.service.config
        self.settings = self.config.load_settings()
        self.require_auth = require_auth or (host not in ("127.0.0.1", "localhost", "::1"))
        self.watch_dir = watch_dir or get_inbox_dir()
        self.inbox = _InboxWatcher(self.watch_dir, self.service)
        self.started_at = time.time()
        self._httpd: ThreadingHTTPServer | None = None

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        daemon = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                sys.stderr.write(f"[roshi-speech-daemon] {self.address_string()} - {format % args}\n")
                sys.stderr.flush()

            def _send_json(
                self,
                code: int,
                data: dict[str, Any],
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def _send_bytes(self, code: int, data: bytes, content_type: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _check_auth(self) -> bool:
                is_local = is_loopback_request(self.client_address[0], self.headers)
                h_cfg = load_hosting_config(daemon.config.config_dir)
                if not is_local:
                    if h_cfg["mode"] != "intranet":
                        self._send_json(
                            403,
                            {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                        )
                        return False
                    if h_cfg.get("require_auth", True):
                        expected = get_effective_bearer_token(
                            daemon.config.config_dir,
                            explicit_token="",
                        ) or daemon.config.load_settings().daemon_token
                        if not verify_bearer_token(self.headers.get("Authorization", ""), expected):
                            self._send_json(
                                401,
                                {"status": "unauthorized", "error": "Missing or invalid Bearer token."},
                                extra_headers={"WWW-Authenticate": "Bearer"},
                            )
                            return False
                    return True
                if not daemon.require_auth:
                    return True
                token = daemon.config.load_settings().daemon_token
                if not token:
                    return True
                if verify_bearer_token(self.headers.get("Authorization", ""), token):
                    return True
                self._send_json(
                    401,
                    {"status": "unauthorized", "error": "Missing or invalid Bearer token."},
                    extra_headers={"WWW-Authenticate": "Bearer"},
                )
                return False

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                qs = urllib.parse.parse_qs(parsed.query)

                if path in ("/health", "/api/v1/health"):
                    h_cfg = load_hosting_config(daemon.config.config_dir)
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "service": "roshi-speech-mcp",
                            "url": SPEECH_DAEMON_URL,
                            "local_hostname": "roshi.speech.local",
                            "hosting_mode": h_cfg["mode"],
                            "pid": os.getpid(),
                            "host": daemon.host,
                            "port": daemon.port,
                            "uptime_seconds": round(time.time() - daemon.started_at, 1),
                            "watch_dir": str(daemon.watch_dir),
                            "inbox_processed": daemon.inbox.processed_count,
                            "kokoro_warm": daemon.service.kokoro_engine._kokoro is not None,
                            "qwen_warm": daemon.service.qwen_engine._proc is not None
                            and daemon.service.qwen_engine._proc.poll() is None,
                            "playback": daemon.service.player.status(),
                        },
                    )
                    return

                if path in ("/", "/index.html"):
                    if not is_loopback_request(self.client_address[0], self.headers):
                        h_cfg = load_hosting_config(daemon.config.config_dir)
                        if h_cfg["mode"] != "intranet":
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                            )
                            return
                    self._send_bytes(200, SPEECH_DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
                    return

                if path == "/manifest.webmanifest":
                    if not is_loopback_request(self.client_address[0], self.headers):
                        h_cfg = load_hosting_config(daemon.config.config_dir)
                        if h_cfg["mode"] != "intranet":
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                            )
                            return
                    manifest_bytes = json.dumps(build_manifest_json(), indent=2).encode("utf-8")
                    self._send_bytes(200, manifest_bytes, "application/manifest+json; charset=utf-8")
                    return

                if path == "/sw.js":
                    if not is_loopback_request(self.client_address[0], self.headers):
                        h_cfg = load_hosting_config(daemon.config.config_dir)
                        if h_cfg["mode"] != "intranet":
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                            )
                            return
                    sw_bytes = SERVICE_WORKER_JS.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Service-Worker-Allowed", "/")
                    self.send_header("Content-Length", str(len(sw_bytes)))
                    self.end_headers()
                    self.wfile.write(sw_bytes)
                    return

                if path.startswith("/assets/"):
                    rel = path[len("/assets/") :].lstrip("/")
                    if ".." in rel or "/" in rel or "\\" in rel:
                        self._send_json(400, {"error": "Invalid asset path"})
                        return
                    asset = _ASSETS_DIR / rel
                    if asset.exists() and asset.is_file():
                        ctype = mimetypes.guess_type(str(asset))[0] or "application/octet-stream"
                        self._send_bytes(200, asset.read_bytes(), ctype)
                        return
                    self._send_json(404, {"error": "Asset not found"})
                    return

                if not self._check_auth():
                    return

                if path == "/api/v1/app/status":
                    self._send_json(200, get_app_status(state_dir=daemon.config.config_dir))
                    return

                if path == "/api/v1/hosting":
                    want_reveal = (qs.get("reveal_token") or ["0"])[0].strip().lower() in ("1", "true", "yes")
                    if want_reveal:
                        try:
                            info = reveal_bearer_token(
                                daemon.config.config_dir,
                                client_ip=self.client_address[0],
                                headers=self.headers,
                                port=daemon.port,
                            )
                            self._send_json(200, info)
                        except PermissionError as exc:
                            self._send_json(403, {"error": str(exc)})
                        return
                    self._send_json(200, get_hosting_info(daemon.config.config_dir, port=daemon.port))
                    return

                if path == "/api/v1/status":
                    s = daemon.config.load_settings()
                    safe_settings = {k: v for k, v in s.to_dict().items() if k != "daemon_token"}
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "service": "roshi-speech-mcp",
                            "url": f"{SPEECH_DAEMON_URL}/",
                            "local_hostname": "roshi.speech.local",
                            "uptime_seconds": round(time.time() - daemon.started_at, 1),
                            "watch_dir": str(daemon.watch_dir),
                            "inbox_processed": daemon.inbox.processed_count,
                            "kokoro_warm": daemon.service.kokoro_engine._kokoro is not None,
                            "qwen_warm": daemon.service.qwen_engine._proc is not None
                            and daemon.service.qwen_engine._proc.poll() is None,
                            "playback": daemon.service.player.status(),
                            "in_quiet_hours_now": daemon.config.is_quiet_hours(s),
                            "profile_count": len(daemon.config.list_profiles()),
                            "settings": safe_settings,
                        },
                    )
                    return

                if path == "/queue":
                    self._send_json(200, daemon.service.player.status())
                elif path == "/voices":
                    self._send_json(200, daemon.service.list_voices("all"))
                else:
                    self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                if not self._check_auth():
                    return
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                try:
                    body = self._read_json()
                except Exception as exc:
                    self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                    return

                try:
                    if path == "/api/v1/app/install":
                        if not is_loopback_request(self.client_address[0], self.headers):
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Desktop app installation is strictly restricted to loopback requests."},
                            )
                            return
                        create_desktop = bool(body.get("create_desktop_shortcut", True))
                        res = install_local_desktop_app(
                            port=daemon.port,
                            state_dir=daemon.config.config_dir,
                            create_desktop_shortcut=create_desktop,
                        )
                        self._send_json(200, res)
                    elif path == "/api/v1/app/dismiss-install":
                        if not is_loopback_request(self.client_address[0], self.headers):
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Dismissing the local app install prompt is strictly restricted to loopback requests."},
                            )
                            return
                        res = dismiss_app_install_prompt(state_dir=daemon.config.config_dir)
                        self._send_json(200, res)
                    elif path == "/api/v1/app/open":
                        if not is_loopback_request(self.client_address[0], self.headers):
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Opening a local desktop window is strictly restricted to loopback requests."},
                            )
                            return
                        prefer_installed = bool(body.get("prefer_installed_app", True))
                        res = open_dashboard_window(
                            port=daemon.port,
                            state_dir=daemon.config.config_dir,
                            ensure_running_fn=lambda: True,
                            allow_daemon_delegation=False,
                            prefer_installed_app=prefer_installed,
                        )
                        self._send_json(200, res)
                    elif path == "/api/v1/hosting":
                        action = str(body.get("action") or "").strip().lower().replace("-", "_")
                        want_reveal = action == "reveal_token" or bool(body.get("reveal_token", False))
                        if want_reveal:
                            try:
                                info = reveal_bearer_token(
                                    daemon.config.config_dir,
                                    client_ip=self.client_address[0],
                                    headers=self.headers,
                                    port=daemon.port,
                                )
                                self._send_json(200, info)
                            except PermissionError as exc:
                                self._send_json(403, {"error": str(exc)})
                            return
                        if action:
                            res = handle_hosting_action(
                                action=action,
                                require_auth=bool(body.get("require_auth", True)),
                                state_dir=daemon.config.config_dir,
                                port=daemon.port,
                            )
                        elif "mode" in body:
                            res = set_hosting_mode(
                                mode=str(body.get("mode") or "local_only"),
                                require_auth=bool(body.get("require_auth", True)),
                                rotate_token=bool(body.get("rotate_token", False)),
                                state_dir=daemon.config.config_dir,
                                port=daemon.port,
                            )
                        elif body.get("rotate_token"):
                            res = handle_hosting_action(
                                action="rotate_token",
                                require_auth=bool(body.get("require_auth", True)),
                                state_dir=daemon.config.config_dir,
                                port=daemon.port,
                            )
                        else:
                            res = get_hosting_info(daemon.config.config_dir, port=daemon.port)
                        self._send_json(200, res)
                    elif path == "/speak":
                        res = daemon.service.speak(
                            text=body.get("text") or body.get("message") or "",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=body.get("ref_audio"),
                            ref_text=body.get("ref_text"),
                            chime=body.get("chime"),
                            priority=body.get("priority") or "normal",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            save_path=body.get("save_path"),
                            audio_format=body.get("audio_format"),
                            clean_markdown=body.get("clean_markdown"),
                            allow_fallback=body.get("allow_fallback"),
                            dedupe_key=body.get("dedupe_key") or "",
                        )
                        self._send_json(200, res)
                    elif path == "/notify":
                        res = daemon.service.notify(
                            event_type=body.get("event_type") or body.get("event") or "attention",
                            message=body.get("message") or body.get("text") or "",
                            title=body.get("title") or "",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            chime=body.get("chime"),
                            priority=body.get("priority"),
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            chime_only=bool(body.get("chime_only", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/chime":
                        res = daemon.service.play_audio_or_chime(
                            chime=body.get("chime") or "attention",
                            device=body.get("device"),
                            volume=body.get("volume"),
                            priority=body.get("priority") or "high",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/play":
                        res = daemon.service.play_audio_or_chime(
                            audio_path=body.get("audio_path"),
                            chime=body.get("chime"),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            priority=body.get("priority") or "normal",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/generate":
                        res = daemon.service.generate_audio_file(
                            text=body.get("text") or "",
                            output_path=body.get("output_path"),
                            audio_format=body.get("format") or body.get("audio_format") or "wav",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=body.get("ref_audio"),
                            ref_text=body.get("ref_text"),
                            quality_model=body.get("quality_model"),
                            chime=body.get("chime"),
                            clean_markdown=bool(body.get("clean_markdown", False)),
                            play=bool(body.get("play", False)),
                            wait=bool(body.get("wait", False)),
                            allow_fallback=bool(body.get("allow_fallback", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/stop":
                        res = daemon.service.player.stop(clear_queue=bool(body.get("clear_queue", True)))
                        self._send_json(200, res)
                    elif path == "/unload":
                        res = daemon.service.qwen_engine.unload()
                        self._send_json(200, res)
                    elif path == "/shutdown":
                        self._send_json(200, {"status": "shutting_down"})
                        threading.Thread(target=daemon.shutdown, daemon=True).start()
                    elif path == "/v1/audio/speech":
                        # OpenAI-compatible local TTS endpoint
                        model_in = str(body.get("model") or "fast").lower()
                        profile_map = {
                            "tts-1": "fast",
                            "kokoro": "fast",
                            "fast": "fast",
                            "magpie": "magpie",
                            "nemo": "magpie",
                            "balanced": "magpie",
                            "tts-1-hd": "quality",
                            "qwen3": "quality",
                            "quality": "quality",
                            "instant": "instant",
                            "system": "instant",
                        }
                        prof = profile_map.get(model_in, "fast")
                        voice_in = str(body.get("voice") or "")
                        # Map OpenAI voice aliases nicely to Kokoro voices when on fast profile
                        oai_voice_map = {
                            "alloy": "af_alloy",
                            "echo": "am_echo",
                            "fable": "bm_fable",
                            "onyx": "am_onyx",
                            "nova": "af_nova",
                            "shimmer": "af_heart",
                        }
                        if prof == "fast" and voice_in.lower() in oai_voice_map:
                            voice_in = oai_voice_map[voice_in.lower()]
                        fmt = str(body.get("response_format") or "wav").lower()
                        res = daemon.service.synthesize(
                            text=str(body.get("input") or ""),
                            profile=prof,
                            voice=voice_in or None,
                            speed=body.get("speed"),
                            instruct=body.get("instructions") or body.get("instruct"),
                            clean_markdown=False,
                            allow_fallback=True,
                        )
                        with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as tmp:
                            tmp_path = Path(tmp.name)
                        try:
                            saved = save_audio_file(res.samples, res.sample_rate, tmp_path, audio_format=fmt)
                            actual = Path(saved["path"])
                            audio_bytes = actual.read_bytes()
                            mime = {
                                "wav": "audio/wav",
                                "mp3": "audio/mpeg",
                                "ogg": "audio/ogg",
                                "flac": "audio/flac",
                                "opus": "audio/opus",
                                "m4a": "audio/mp4",
                            }.get(saved["format"], "application/octet-stream")
                            self.send_response(200)
                            self.send_header("Content-Type", mime)
                            self.send_header("Content-Length", str(len(audio_bytes)))
                            self.end_headers()
                            self.wfile.write(audio_bytes)
                        finally:
                            tmp_path.unlink(missing_ok=True)
                    else:
                        self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})
                except ValueError as exc:
                    self._send_json(400, {"status": "error", "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"status": "error", "error": str(exc)})

        return Handler

    def serve_forever(self) -> None:
        from .hosting import LOCAL_HOSTNAME as _LAN_CANON_HOST, get_effective_bearer_token
        from .lan_share import wrap_handler_with_lan_share

        def _lan_state(_h: Any) -> dict[str, Any]:
            hc = load_hosting_config(self.config.config_dir)
            tok = str(
                get_effective_bearer_token(self.config.config_dir)
                or self.settings.daemon_token
                or hc.get("bearer_token")
                or ""
            ).strip()
            return {
                "intranet_enabled": str(hc.get("mode") or "local_only") == "intranet" or self.host in ("0.0.0.0", "::"),
                "require_auth": bool(hc.get("require_auth", True)),
                "bearer_token": tok,
                "port": int(self.port),
            }

        wrapped_handler = wrap_handler_with_lan_share(
            self._build_handler(),
            service_name="Roshi's Speech Studio",
            local_hostname=_LAN_CANON_HOST,
            get_state_fn=_lan_state,
        )
        from .lan_share import bind_http_server_with_fallback

        self._httpd, _actual_port, _fell_back = bind_http_server_with_fallback(
            ThreadingHTTPServer, self.host, self.port, wrapped_handler
        )
        actual_port = self._httpd.server_address[1]
        self.port = actual_port
        _atomic_write_json(
            self.config.daemon_info_path,
            {
                "pid": os.getpid(),
                "host": self.host,
                "port": actual_port,
                "token": self.settings.daemon_token,
                "require_auth": self.require_auth,
                "watch_dir": str(self.watch_dir),
                "started_at": self.started_at,
            },
        )
        self.inbox.start()
        try:
            from .roshi_ecosystem import register_async

            h_cfg = load_hosting_config(self.config.config_dir)
            register_async(
                server_id="roshi-speech-mcp",
                name="Roshi's Speech MCP",
                blurb="100% local speech output, chimes, Kokoro-82M / Magpie / Qwen3-TTS, and trigger daemon.",
                local_hostname="roshi.speech.local",
                port=actual_port,
                bind_host=self.host,
                expected_exposure=h_cfg["mode"],
                category="media",
                avatar_preset="media-wave",
                health_url=f"{SPEECH_DAEMON_URL}/health",
            )
        except Exception:
            pass
        sys.stderr.write(
            f"[roshi-speech-daemon] Ready at {SPEECH_DAEMON_URL} "
            f"(internal bind {self.host}:{actual_port}, inbox: {self.watch_dir})\n"
        )
        sys.stderr.flush()
        try:
            self._httpd.serve_forever()
        finally:
            self.inbox.stop()
            self.service.qwen_engine.unload()
            try:
                self.config.daemon_info_path.unlink(missing_ok=True)
            except OSError:
                pass

    def shutdown(self) -> None:
        self.inbox.stop()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
