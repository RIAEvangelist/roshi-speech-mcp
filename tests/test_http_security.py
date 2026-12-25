"""HTTP/HTTPS security regression tests for Roshi's Speech MCP."""

from __future__ import annotations

import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from speech_mcp import hosting
from speech_mcp.chimes import synthesize_chime
from speech_mcp.config import ConfigStore
from speech_mcp.daemon import SpeechTriggerDaemon
from speech_mcp.engines import SpeechService, SynthesisResult
from speech_mcp.lan_share import (
    evaluate_http_security,
    is_allowed_host_header,
    is_allowed_request_origin,
)


def _raw_http(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn.request(method, path, body=body, headers=dict(headers or {}))
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, raw
    finally:
        conn.close()


def _start_isolated_daemon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[SpeechTriggerDaemon, ConfigStore]:
    monkeypatch.setenv("ROSHI_SERVER_MANAGER_AUTO_REGISTER", "0")
    monkeypatch.setenv("ROSHI_SPEECH_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("ROSHI_SPEECH_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(hosting, "register_with_server_manager", lambda **kw: {"registered": False})
    monkeypatch.setattr(hosting, "detect_lan_ipv4_addresses", lambda: ["192.168.12.34"])

    store = ConfigStore(config_dir=tmp_path / "cfg")
    svc = SpeechService(config_store=store)
    fake_samples = synthesize_chime("ping", sample_rate=24000)

    def fake_synth(*args, **kwargs):
        return SynthesisResult(
            samples=fake_samples,
            sample_rate=24000,
            engine="kokoro",
            profile=str(kwargs.get("profile") or "fast"),
            voice=str(kwargs.get("voice") or "af_heart"),
            model="kokoro-v1.0.onnx",
            synthesis_seconds=0.04,
            duration_seconds=0.3,
        )

    svc.synthesize = fake_synth  # type: ignore[method-assign]
    svc.player._play_now = lambda item: None  # type: ignore[method-assign]

    daemon = SpeechTriggerDaemon(
        host="127.0.0.1",
        port=0,
        watch_dir=tmp_path / "out" / "inbox",
        service=svc,
    )
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    for _ in range(40):
        if daemon.port != 0 and store.daemon_info_path.exists():
            break
        time.sleep(0.05)
    assert daemon.port != 0
    return daemon, store


def test_http_security_unit_helpers() -> None:
    assert is_allowed_host_header("127.0.0.1:8790", local_hostname="roshi.speech.local") is True
    assert is_allowed_host_header("roshi.speech.local", local_hostname="roshi.speech.local") is True
    assert is_allowed_host_header("roshi.speech.localhost", local_hostname="roshi.speech.local") is True
    assert is_allowed_host_header("evil.example:9999", local_hostname="roshi.speech.local") is False
    assert is_allowed_host_header("attacker.local", local_hostname="roshi.speech.local") is False
    assert is_allowed_host_header("", local_hostname="roshi.speech.local") is False

    assert is_allowed_request_origin("https://ai.precrisis.ai", path="/api/v1/health", local_hostname="roshi.speech.local") is True
    assert is_allowed_request_origin("https://app.bosslibraries.com", path="/api/v1/health", local_hostname="roshi.speech.local") is True
    assert is_allowed_request_origin("https://sub.thewizardnexus.com", path="/api/v1/health", local_hostname="roshi.speech.local") is True
    assert is_allowed_request_origin("https://ai.precrisis.ai", path="/api/v1/settings", local_hostname="roshi.speech.local") is False
    assert is_allowed_request_origin("https://evil.example", path="/api/v1/health", local_hostname="roshi.speech.local") is False

    sec_host = evaluate_http_security("GET", "/health", {"Host": "evil.example:9999"}, local_hostname="roshi.speech.local")
    assert sec_host["allowed"] is False and sec_host["status"] == 421


def test_speech_http_security_live_wrapped_and_native(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    daemon, store = _start_isolated_daemon(tmp_path, monkeypatch)
    port = int(daemon.port)
    try:
        # 1. Host DNS-rebinding protection -> 421 + nosniff
        for bad_host in ("evil.example:9999", "attacker.local", "127.0.0.1@evil.example"):
            st, hdrs, _ = _raw_http(port, "GET", "/health", headers={"Host": bad_host, "Connection": "close"})
            assert st == 421
            assert hdrs.get("x-content-type-options") == "nosniff"

        for ok_host in (f"127.0.0.1:{port}", "roshi.speech.local", "roshi.speech.localhost"):
            st, hdrs, _ = _raw_http(port, "GET", "/api/v1/health", headers={"Host": ok_host, "Connection": "close"})
            assert st == 200
            assert hdrs.get("x-content-type-options") == "nosniff"

        # 2. Cross-origin / Referer / Sec-Fetch-Site mutating requests -> 403 and NO state mutation
        assert store.load_settings().muted is False
        st_org, hdr_org, _ = _raw_http(
            port,
            "POST",
            "/api/v1/settings",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Origin": "https://evil.example",
                "Content-Type": "application/json",
                "Connection": "close",
            },
            body=json.dumps({"muted": True}).encode("utf-8"),
        )
        assert st_org == 403
        assert hdr_org.get("x-content-type-options") == "nosniff"
        assert store.load_settings().muted is False

        st_ref, _, _ = _raw_http(
            port,
            "POST",
            "/api/v1/settings",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Referer": "https://evil.example/attack.html",
                "Content-Type": "application/json",
                "Connection": "close",
            },
            body=json.dumps({"muted": True}).encode("utf-8"),
        )
        assert st_ref == 403
        assert store.load_settings().muted is False

        st_sfs, _, _ = _raw_http(
            port,
            "POST",
            "/api/v1/settings",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Sec-Fetch-Site": "cross-site",
                "Content-Type": "application/json",
                "Connection": "close",
            },
            body=json.dumps({"muted": True}).encode("utf-8"),
        )
        assert st_sfs == 403
        assert store.load_settings().muted is False

        # 3. Chrome PNA OPTIONS preflight rejection for disallowed origin
        st_pna_bad, hdr_pna_bad, _ = _raw_http(
            port,
            "OPTIONS",
            "/api/v1/health",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Origin": "https://evil.example",
                "Access-Control-Request-Private-Network": "true",
                "Connection": "close",
            },
        )
        assert st_pna_bad == 403
        assert "access-control-allow-origin" not in hdr_pna_bad
        assert "access-control-allow-private-network" not in hdr_pna_bad
        assert hdr_pna_bad.get("x-content-type-options") == "nosniff"

        # Allowlisted TWiN origin PNA preflight succeeds with 204
        st_pna_ok, hdr_pna_ok, _ = _raw_http(
            port,
            "OPTIONS",
            "/api/v1/health",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Origin": "https://ai.precrisis.ai",
                "Access-Control-Request-Private-Network": "true",
                "Connection": "close",
            },
        )
        assert st_pna_ok == 204
        assert hdr_pna_ok.get("access-control-allow-origin") == "https://ai.precrisis.ai"
        assert hdr_pna_ok.get("access-control-allow-private-network") == "true"
        assert hdr_pna_ok.get("x-content-type-options") == "nosniff"

        # 4. Valid loopback GET / POST succeeds and includes X-Content-Type-Options: nosniff
        st_root, hdr_root, _ = _raw_http(port, "GET", "/", headers={"Host": f"127.0.0.1:{port}", "Connection": "close"})
        assert st_root == 200
        assert hdr_root.get("x-content-type-options") == "nosniff"

        st_ok, hdr_ok, _ = _raw_http(
            port,
            "POST",
            "/api/v1/settings",
            headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json", "Connection": "close"},
            body=json.dumps({"muted": True}).encode("utf-8"),
        )
        assert st_ok == 200
        assert hdr_ok.get("x-content-type-options") == "nosniff"
        assert store.load_settings().muted is True

        # Raw audio upload still allowed on loopback /api/v1/reference/upload, blocked cross-origin
        st_up_bad, _, _ = _raw_http(
            port,
            "POST",
            "/api/v1/reference/upload",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Origin": "https://evil.example",
                "Content-Type": "audio/wav",
                "X-Filename": "evil.wav",
                "Connection": "close",
            },
            body=b"RIFF\x00\x00\x00\x00WAVE",
        )
        assert st_up_bad == 403
        st_up_ok, hdr_up_ok, _ = _raw_http(
            port,
            "POST",
            "/api/v1/reference/upload",
            headers={
                "Host": f"127.0.0.1:{port}",
                "Content-Type": "audio/wav",
                "X-Filename": "good.wav",
                "Connection": "close",
            },
            body=b"RIFF\x00\x00\x00\x00WAVE",
        )
        assert st_up_ok == 200
        assert hdr_up_ok.get("x-content-type-options") == "nosniff"

        # 5. LAN Bearer auth continues working in intranet mode
        hosting.set_hosting_mode(mode="intranet", require_auth=True, state_dir=store.config_dir, sync_server_manager=False)
        tok = hosting.get_effective_bearer_token(store.config_dir)
        st_lan_401, _, _ = _raw_http(
            port,
            "GET",
            "/api/v1/status",
            headers={"Host": f"127.0.0.1:{port}", "X-Forwarded-For": "192.168.1.44", "Connection": "close"},
        )
        assert st_lan_401 == 401
        st_lan_200, hdr_lan_200, _ = _raw_http(
            port,
            "GET",
            "/api/v1/status",
            headers={
                "Host": f"127.0.0.1:{port}",
                "X-Forwarded-For": "192.168.1.44",
                "Authorization": f"Bearer {tok}",
                "Connection": "close",
            },
        )
        assert st_lan_200 == 200
        assert hdr_lan_200.get("x-content-type-options") == "nosniff"

        # 6. Native unwrapped Handler directly enforces 421 / 403 / PNA / nosniff
        from http.server import ThreadingHTTPServer

        native_srv = ThreadingHTTPServer(("127.0.0.1", 0), daemon._build_handler())
        native_port = int(native_srv.server_address[1])
        threading.Thread(target=native_srv.serve_forever, daemon=True).start()
        try:
            assert _raw_http(native_port, "GET", "/health", headers={"Host": "evil.example:9999", "Connection": "close"})[0] == 421
            assert (
                _raw_http(
                    native_port,
                    "OPTIONS",
                    "/health",
                    headers={
                        "Host": f"127.0.0.1:{native_port}",
                        "Origin": "https://evil.example",
                        "Access-Control-Request-Private-Network": "true",
                        "Connection": "close",
                    },
                )[0]
                == 403
            )
            st_n, hdr_n, _ = _raw_http(
                native_port, "GET", "/health", headers={"Host": f"127.0.0.1:{native_port}", "Connection": "close"}
            )
            assert st_n == 200
            assert hdr_n.get("x-content-type-options") == "nosniff"
        finally:
            native_srv.shutdown()
            native_srv.server_close()
    finally:
        daemon.shutdown()
