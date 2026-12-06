"""Unit & HTTP tests for Rule 12 Native Chromeless Desktop App, PWA & Installer in Roshi's Speech MCP."""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from speech_mcp import cli, daemon as daemon_mod, desktop_app, hosting, server
from speech_mcp.config import ConfigStore
from speech_mcp.daemon import SpeechTriggerDaemon
from speech_mcp.engines import SpeechService


def _http_req(
    opener: urllib.request.OpenerDirector,
    url: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def test_manifest_service_worker_widget_and_ico(tmp_path: Path) -> None:
    manifest = desktop_app.build_manifest_json()
    assert manifest["name"] == "Roshi's Speech"
    assert manifest["short_name"] == "Roshi Speech"
    assert manifest["display"] == "standalone"
    assert manifest["background_color"] == "#08101c"
    assert manifest["theme_color"] == "#08101c"
    assert manifest["icons"][0]["src"] == "/assets/logo.png"

    assert "skipWaiting" in desktop_app.SERVICE_WORKER_JS
    assert "clients.claim" in desktop_app.SERVICE_WORKER_JS

    widget = desktop_app.render_app_install_widget()
    assert "Install Roshi&#x27;s Speech as a Local Desktop App" in widget
    assert "beforeinstallprompt" in widget
    assert "/api/v1/app/install" in widget
    assert "/api/v1/app/dismiss-install" in widget
    assert "Not now" in widget
    assert "https://roshi.speech.local/" in widget
    assert "http://127.0.0.1:" not in widget

    ico_out = desktop_app.png_to_ico(desktop_app.DEFAULT_LOGO_PATH, tmp_path / "speech.ico")
    assert ico_out is not None and ico_out.exists()
    assert ico_out.read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_install_detect_and_dismiss_desktop_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state_dir = tmp_path / "state"
    sm_dir = tmp_path / "StartMenu" / "Roshi Apps"
    desk_dir = tmp_path / "Desktop"
    apps_dir = tmp_path / "Apps"

    monkeypatch.setattr(
        desktop_app,
        "_windows_search_dirs",
        lambda start_menu_dir=None, desktop_dir=None: [
            (sm_dir, "desktop_app"),
            (desk_dir, "desktop_app"),
        ],
    )
    monkeypatch.setattr(desktop_app, "find_app_mode_browser", lambda: (r"C:\Fake\msedge.exe", "Microsoft Edge"))

    if sys.platform == "win32":
        def fake_lnk(shortcut_path: Path, **_kwargs) -> bool:
            shortcut_path.parent.mkdir(parents=True, exist_ok=True)
            shortcut_path.write_bytes(b"FAKE_LNK")
            return True

        monkeypatch.setattr(desktop_app, "_create_windows_lnk", fake_lnk)

    before = desktop_app.find_installed_pwa_or_app(
        state_dir=state_dir,
        start_menu_dir=sm_dir,
        desktop_dir=desk_dir,
        applications_dir=apps_dir,
    )
    assert before["installed"] is False
    assert before["dismissed"] is False
    assert before["canonical_url"] == "https://roshi.speech.local/"

    dismissed = desktop_app.dismiss_app_install_prompt(state_dir=state_dir)
    assert dismissed["dismissed"] is True

    rec = desktop_app.install_local_desktop_app(
        state_dir=state_dir,
        start_menu_dir=sm_dir,
        desktop_dir=desk_dir,
        applications_dir=apps_dir,
    )
    assert rec["installed"] is True
    assert rec["dismissed"] is False
    assert rec["canonical_url"] == "https://roshi.speech.local/"
    assert Path(rec["shortcut_path"]).exists()
    assert (state_dir / "app_install.json").exists()
    assert "http://127.0.0.1:" not in json.dumps(rec)

    after = desktop_app.find_installed_pwa_or_app(
        state_dir=state_dir,
        start_menu_dir=sm_dir,
        desktop_dir=desk_dir,
        applications_dir=apps_dir,
    )
    assert after["installed"] is True
    assert after["shortcut_path"] == rec["shortcut_path"]


def test_open_dashboard_window_prefers_installed_pwa_then_chromeless_and_delegates_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_dir = tmp_path / "state"
    fake_pwa = tmp_path / "Chrome Apps" / "Roshi's Speech.lnk"
    fake_pwa.parent.mkdir(parents=True, exist_ok=True)
    fake_pwa.write_bytes(b"PWA_LNK")

    launched: list[str] = []
    monkeypatch.setattr(
        desktop_app,
        "get_desktop_session_info",
        lambda: {"os": "win32", "desktop_name": "Default", "is_interactive_default": True, "warning": ""},
    )
    monkeypatch.setattr(
        desktop_app,
        "find_installed_pwa_or_app",
        lambda **_kw: {
            "installed": True,
            "kind": "pwa",
            "shortcut_path": str(fake_pwa),
            "all_shortcuts": [str(fake_pwa)],
            "dismissed": False,
            "canonical_url": "https://roshi.speech.local/",
        },
    )
    monkeypatch.setattr(
        desktop_app,
        "_launch_installed_shortcut",
        lambda path: (launched.append(path) or True, 4321),
    )
    monkeypatch.setattr(desktop_app, "_promote_dashboard_window", lambda *a, **kw: None)

    res_pwa = desktop_app.open_dashboard_window(
        state_dir=state_dir,
        ensure_running_fn=lambda: True,
        prefer_installed_app=True,
    )
    assert res_pwa["opened"] is True
    assert res_pwa["launch_method"] == "installed_pwa"
    assert res_pwa["url"] == "https://roshi.speech.local/"
    assert launched == [str(fake_pwa)]
    assert "http://127.0.0.1:" not in json.dumps(res_pwa)

    # Chromeless browser fallback
    spawned_cmds: list[list[str]] = []

    class DummyProc:
        pid = 8888

    def fake_popen(cmd, **_kw):
        spawned_cmds.append(cmd)
        return DummyProc()

    monkeypatch.setattr(
        desktop_app,
        "find_installed_pwa_or_app",
        lambda **_kw: {"installed": False, "kind": "none", "shortcut_path": "", "all_shortcuts": [], "dismissed": False},
    )
    monkeypatch.setattr(desktop_app, "find_app_mode_browser", lambda: (r"C:\Fake\msedge.exe", "Microsoft Edge"))
    monkeypatch.setattr(desktop_app, "_canonical_https_reachable", lambda *_a, **_kw: True)
    monkeypatch.setattr(desktop_app.subprocess, "Popen", fake_popen)

    res_app = desktop_app.open_dashboard_window(
        state_dir=state_dir,
        ensure_running_fn=lambda: True,
    )
    assert res_app["opened"] is True
    assert res_app["launch_method"] == "chromeless_browser:Microsoft Edge"
    assert res_app["url"] == "https://roshi.speech.local/"
    assert any(arg == "--app=https://roshi.speech.local/" for arg in spawned_cmds[0])
    assert "--window-size=1120,840" in spawned_cmds[0]

    # Isolated Windows desktop delegates via loopback POST /api/v1/app/open
    monkeypatch.setattr(
        desktop_app,
        "get_desktop_session_info",
        lambda: {"os": "win32", "desktop_name": "exebox-77", "is_interactive_default": False, "warning": "isolated"},
    )
    delegated_calls: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        desktop_app,
        "_delegate_open_via_loopback",
        lambda port, prefer_installed_app=True: (
            delegated_calls.append((port, prefer_installed_app))
            or {"opened": True, "launch_method": "installed_desktop_app", "url": "https://roshi.speech.local/"}
        ),
    )

    res_del = desktop_app.open_dashboard_window(
        port=8765,
        state_dir=state_dir,
        ensure_running_fn=lambda: True,
    )
    assert res_del["opened"] is True
    assert res_del["launch_method"] == "daemon_delegated:installed_desktop_app"
    assert res_del["url"] == "https://roshi.speech.local/"
    assert delegated_calls == [(8765, True)]


def test_daemon_pwa_and_loopback_app_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hosting, "register_with_server_manager", lambda **kw: {"registered": False})
    monkeypatch.setattr(
        desktop_app,
        "_windows_search_dirs",
        lambda start_menu_dir=None, desktop_dir=None: [(tmp_path / "sm", "desktop_app")],
    )
    monkeypatch.setattr(
        daemon_mod,
        "install_local_desktop_app",
        lambda **kw: {
            "installed": True,
            "kind": "desktop_app",
            "canonical_url": "https://roshi.speech.local/",
            "shortcut_path": str(tmp_path / "sm" / "Roshi's Speech.lnk"),
        },
    )
    monkeypatch.setattr(
        daemon_mod,
        "open_dashboard_window",
        lambda **kw: {
            "opened": True,
            "launch_method": "installed_desktop_app",
            "url": "https://roshi.speech.local/",
            "canonical_url": "https://roshi.speech.local/",
        },
    )

    store = ConfigStore(config_dir=tmp_path / "cfg")
    svc = SpeechService(config_store=store)
    daemon = SpeechTriggerDaemon(
        host="127.0.0.1",
        port=0,
        watch_dir=tmp_path / "inbox",
        service=svc,
    )
    t = threading.Thread(target=daemon.serve_forever, daemon=True)
    t.start()
    for _ in range(40):
        if daemon.port != 0 and store.daemon_info_path.exists():
            break
        time.sleep(0.05)

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = f"http://127.0.0.1:{daemon.port}"
    try:
        st, _hdrs, raw_html = _http_req(opener, f"{base}/")
        assert st == 200
        page = raw_html.decode("utf-8")
        assert '<link rel="manifest" href="/manifest.webmanifest"' in page
        assert "Install Roshi&#x27;s Speech as a Local Desktop App" in page
        assert "http://127.0.0.1:" not in page

        st, hdrs, raw_mf = _http_req(opener, f"{base}/manifest.webmanifest")
        assert st == 200
        assert "application/manifest+json" in hdrs.get("Content-Type", "")
        mf = json.loads(raw_mf.decode("utf-8"))
        assert mf["name"] == "Roshi's Speech"
        assert mf["display"] == "standalone"

        st, hdrs, raw_sw = _http_req(opener, f"{base}/sw.js")
        assert st == 200
        assert "javascript" in hdrs.get("Content-Type", "")
        assert b"skipWaiting" in raw_sw

        st, _, raw_status = _http_req(opener, f"{base}/api/v1/app/status")
        assert st == 200
        app_st = json.loads(raw_status.decode("utf-8"))
        assert app_st["installed"] is False
        assert app_st["canonical_url"] == "https://roshi.speech.local/"

        st, _, raw_ins = _http_req(opener, f"{base}/api/v1/app/install", method="POST", body={"create_desktop_shortcut": True})
        assert st == 200
        assert json.loads(raw_ins.decode("utf-8"))["installed"] is True

        st, _, raw_dis = _http_req(opener, f"{base}/api/v1/app/dismiss-install", method="POST", body={})
        assert st == 200
        assert json.loads(raw_dis.decode("utf-8"))["dismissed"] is True

        st, _, raw_open = _http_req(opener, f"{base}/api/v1/app/open", method="POST", body={})
        assert st == 200
        open_data = json.loads(raw_open.decode("utf-8"))
        assert open_data["opened"] is True
        assert open_data["url"] == "https://roshi.speech.local/"

        # Enable intranet and confirm non-loopback requests STILL get 403 on loopback-only app routes
        hosting.set_hosting_mode(mode="intranet", require_auth=True, state_dir=store.config_dir, sync_server_manager=False)
        tok = hosting.get_effective_bearer_token(store.config_dir)
        lan_headers = {"X-Forwarded-For": "192.168.7.55", "Authorization": f"Bearer {tok}"}
        for ep in ("/api/v1/app/install", "/api/v1/app/dismiss-install", "/api/v1/app/open"):
            st_blk, _, _ = _http_req(opener, f"{base}{ep}", method="POST", body={}, headers=lan_headers)
            assert st_blk == 403
    finally:
        daemon.shutdown()


def test_mcp_tool_and_cli_desktop_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ROSHI_SPEECH_CONFIG_DIR", str(tmp_path))
    assert "open_dashboard" in server.mcp._tool_manager._tools

    monkeypatch.setattr(
        server,
        "open_dashboard_window",
        lambda **kw: {
            "opened": True,
            "launch_method": "installed_desktop_app",
            "url": "https://roshi.speech.local/",
            "canonical_url": "https://roshi.speech.local/",
        },
    )
    res = server.open_dashboard()
    assert res["opened"] is True
    assert res["url"] == "https://roshi.speech.local/"
    assert "http://127.0.0.1:" not in json.dumps(res)

    monkeypatch.setattr(
        cli,
        "open_dashboard_window",
        lambda **kw: {"opened": True, "url": "https://roshi.speech.local/", "launch_method": "installed_pwa"},
    )
    monkeypatch.setattr(
        cli,
        "install_local_desktop_app",
        lambda **kw: {"installed": True, "canonical_url": "https://roshi.speech.local/"},
    )

    assert cli.main(["hosting", "open-dashboard"]) == 0
    out_open = json.loads(capsys.readouterr().out)
    assert out_open["opened"] is True
    assert out_open["url"] == "https://roshi.speech.local/"

    assert cli.main(["hosting", "install-app", "--no-desktop-shortcut"]) == 0
    out_inst = json.loads(capsys.readouterr().out)
    assert out_inst["installed"] is True
    assert out_inst["canonical_url"] == "https://roshi.speech.local/"
