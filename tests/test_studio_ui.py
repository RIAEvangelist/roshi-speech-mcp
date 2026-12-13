"""Comprehensive tests for Roshi's Speech Studio UI and REST backend endpoints."""

from __future__ import annotations

import base64
import io
import json
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from speech_mcp import hosting
from speech_mcp.chimes import synthesize_chime
from speech_mcp.config import ConfigStore
from speech_mcp.daemon import SpeechTriggerDaemon
from speech_mcp.engines import SpeechService, SynthesisResult


def _make_wav_bytes(duration_sec: float = 0.25, sr: int = 24000) -> bytes:
    samples = np.zeros(int(duration_sec * sr), dtype="<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


def _http_call(
    opener: urllib.request.OpenerDirector,
    url: str,
    *,
    method: str = "GET",
    body: dict | bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    hdrs = dict(headers or {})
    data: bytes | None = None
    if isinstance(body, dict):
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(body, bytes):
        data = body
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def _start_test_daemon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
    t = threading.Thread(target=daemon.serve_forever, daemon=True)
    t.start()
    for _ in range(40):
        if daemon.port != 0 and store.daemon_info_path.exists():
            break
        time.sleep(0.05)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return daemon, store, opener, f"http://127.0.0.1:{daemon.port}"


def test_studio_ui_markup_and_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    daemon, _store, opener, base = _start_test_daemon(tmp_path, monkeypatch)
    try:
        st, _hdrs, raw_html = _http_call(opener, f"{base}/")
        assert st == 200
        page = raw_html.decode("utf-8")
        # Brand palette & studio controls
        assert "#08101c" in page
        assert "#d4a853" in page
        assert "#38bdf8" in page
        assert "pane-resizer" in page
        assert "toggleLeftPane()" in page
        assert "toggleRightPane()" in page
        assert "toggleTheaterMode()" in page
        assert "toggleFullscreenMode()" in page
        assert "fullscreenchange" in page
        # Mokugyo & mallet loader
        assert "/assets/mokugyo.png" in page
        assert "/assets/mokugyo-mallet.png" in page
        # Mode tabs & cloning guidance
        assert "Standard / Fast" in page
        assert "Studio Quality (Instruct)" in page
        assert "Voice Design" in page
        assert "Voice Cloning" in page
        assert "Qwen3-TTS 1.7B-Base" in page
        assert "Transcribe via Transcription MCP" in page
        assert "Save as Reusable Cloned Voice Profile" in page
        # Canonical URLs only (zero raw 127.0.0.1)
        assert "https://roshi.speech.local/" in page
        assert "https://roshi.models.local/" in page
        assert "http://127.0.0.1:" not in page

        # Static assets served cleanly
        for asset_name in ("logo.png", "mokugyo.png", "mokugyo-mallet.png"):
            ast_code, ast_hdrs, ast_bytes = _http_call(opener, f"{base}/assets/{asset_name}")
            assert ast_code == 200
            assert ast_bytes.startswith(b"\x89PNG")
            assert "image/png" in ast_hdrs.get("Content-Type", "")
    finally:
        daemon.shutdown()


def test_studio_state_audition_chime_and_generated_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daemon, _store, opener, base = _start_test_daemon(tmp_path, monkeypatch)
    try:
        # 1. Studio state + alias
        for ep in ("/api/v1/studio/state", "/api/v1/studio/models"):
            code, _h, raw = _http_call(opener, f"{base}{ep}")
            assert code == 200
            data = json.loads(raw.decode("utf-8"))
            assert data["status"] == "ok"
            assert "daemon_token" not in json.dumps(data)
            assert "kokoro" in data["voices"]
            assert "magpie" in data["voices"]
            assert "qwen3" in data["voices"]
            assert "model_details" in data["engines"]["quality"]
            assert "variants" in data["engines"]["fast"]

        # 2. Chime preview
        code, hdrs, wav_data = _http_call(opener, f"{base}/api/v1/chime/preview?name=attention")
        assert code == 200
        assert "audio/wav" in hdrs.get("Content-Type", "")
        assert wav_data.startswith(b"RIFF")

        # 3. Browser audition does not write to generated/
        code, hdrs, aud_bytes = _http_call(
            opener,
            f"{base}/api/v1/audition",
            method="POST",
            body={"text": "Preview this voice", "profile": "fast", "voice": "af_heart:0.6+am_michael:0.4"},
        )
        assert code == 200
        assert aud_bytes.startswith(b"RIFF")
        assert hdrs.get("X-Speech-Engine") == "kokoro"
        assert list((tmp_path / "out" / "generated").glob("*.wav")) == []

        # 4. Generate audio file -> appears in history, supports Range + download + delete
        code, _h, gen_raw = _http_call(
            opener,
            f"{base}/generate",
            method="POST",
            body={"text": "Saved studio briefing", "profile": "fast", "audio_format": "wav"},
        )
        assert code == 200
        gen_data = json.loads(gen_raw.decode("utf-8"))
        assert gen_data["audio_url"].startswith("/api/v1/generated/")
        fname = gen_data["audio_url"].rsplit("/", 1)[-1]

        code, _h, hist_raw = _http_call(opener, f"{base}/api/v1/generated")
        assert code == 200
        items = json.loads(hist_raw.decode("utf-8"))["items"]
        assert any(it["filename"] == fname and it["text_preview"] == "Saved studio briefing" for it in items)

        # Range request (206 Partial Content)
        code, rng_hdrs, rng_bytes = _http_call(
            opener, f"{base}/api/v1/generated/{fname}", headers={"Range": "bytes=0-11"}
        )
        assert code == 206
        assert len(rng_bytes) == 12
        assert rng_bytes.startswith(b"RIFF")
        assert "Content-Range" in rng_hdrs

        # Download header
        code, dl_hdrs, _ = _http_call(opener, f"{base}/api/v1/generated/{fname}?download=1")
        assert code == 200
        assert "attachment" in dl_hdrs.get("Content-Disposition", "")

        # Path traversal blocked
        code, _h, _ = _http_call(opener, f"{base}/api/v1/generated/..%2Fconfig.json")
        assert code in (400, 404)

        # Delete generated file
        code, _h, _ = _http_call(opener, f"{base}/api/v1/generated/{fname}", method="DELETE")
        assert code == 200
        code, _h, hist_after = _http_call(opener, f"{base}/api/v1/generated")
        assert not any(it["filename"] == fname for it in json.loads(hist_after.decode("utf-8"))["items"])
    finally:
        daemon.shutdown()


def test_reference_upload_transcribe_profiles_models_and_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daemon, store, opener, base = _start_test_daemon(tmp_path, monkeypatch)
    try:
        wav_bytes = _make_wav_bytes(duration_sec=0.3)

        # 1. JSON base64 upload
        b64 = base64.b64encode(wav_bytes).decode("ascii")
        code, _h, up_raw = _http_call(
            opener,
            f"{base}/api/v1/reference/upload",
            method="POST",
            body={"filename": "speaker_sample.wav", "data_base64": f"data:audio/wav;base64,{b64}"},
        )
        assert code == 200
        up = json.loads(up_raw.decode("utf-8"))
        assert up["filename"].endswith("speaker_sample.wav")
        ref_fname = up["filename"]

        # 2. Raw binary upload
        code, _h, up2_raw = _http_call(
            opener,
            f"{base}/api/v1/reference/upload",
            method="POST",
            body=wav_bytes,
            headers={"Content-Type": "audio/wav", "X-Filename": "raw_clip.wav"},
        )
        assert code == 200
        ref_fname2 = json.loads(up2_raw.decode("utf-8"))["filename"]

        # 3. List & stream reference clip
        code, _h, list_raw = _http_call(opener, f"{base}/api/v1/reference")
        assert code == 200
        names = [x["filename"] for x in json.loads(list_raw.decode("utf-8"))["items"]]
        assert ref_fname in names and ref_fname2 in names

        code, _h, streamed = _http_call(opener, f"{base}/api/v1/reference/{ref_fname}")
        assert code == 200
        assert streamed.startswith(b"RIFF")

        # 4. Transcribe reference clip via Transcription MCP (mocked runtime + missing fallback)
        with patch("speech_mcp.engines.detect_transcription_mcp", return_value={"ready": False, "installed": False}):
            code, _h, tx_miss = _http_call(
                opener,
                f"{base}/api/v1/reference/transcribe",
                method="POST",
                body={"ref_audio": ref_fname},
            )
            assert code == 422
            assert json.loads(tx_miss.decode("utf-8"))["status"] == "transcription_mcp_not_installed"

        def fake_transcribe(ref_audio: str, allow_arbitrary: bool = True):
            return {"status": "ok", "text": "Hello world from synthetic reference clip.", "engine": "roshi-transcription-mcp / NeMo-Speech.cpp"}

        with patch.object(daemon.service, "transcribe_reference_clip", side_effect=fake_transcribe):
            code, _h, tx_ok = _http_call(
                opener,
                f"{base}/api/v1/reference/transcribe",
                method="POST",
                body={"ref_audio": ref_fname},
            )
            assert code == 200
            assert json.loads(tx_ok.decode("utf-8"))["text"] == "Hello world from synthetic reference clip."

        # 5. Save & delete cloned voice profile
        code, _h, pf_save = _http_call(
            opener,
            f"{base}/api/v1/profiles",
            method="POST",
            body={
                "action": "save",
                "name": "synthetic-clone",
                "engine": "qwen3",
                "profile": "clone",
                "voice": "clone",
                "ref_audio": ref_fname,
                "ref_text": "Hello world from synthetic reference clip.",
                "language": "English",
            },
        )
        assert code == 200
        saved_profiles = json.loads(pf_save.decode("utf-8"))["profiles"]
        assert "synthetic-clone" in saved_profiles
        assert Path(saved_profiles["synthetic-clone"]["ref_audio"]).name == ref_fname

        code, _h, pf_del = _http_call(
            opener,
            f"{base}/api/v1/profiles",
            method="POST",
            body={"action": "delete", "name": "synthetic-clone"},
        )
        assert code == 200
        assert "synthetic-clone" not in json.loads(pf_del.decode("utf-8"))["profiles"]

        # 6. Model pull/load/unload + VRAM reclaim + settings
        with patch("speech_mcp.daemon.pull_qwen_model", return_value={"status": "ok", "model_alias": "0.6b-base", "cached": True}):
            code, _h, pull_res = _http_call(
                opener,
                f"{base}/api/v1/models/pull",
                method="POST",
                body={"engine": "qwen3", "model_id": "0.6b-base", "sync": True},
            )
            assert code == 200
            pull_data = json.loads(pull_res.decode("utf-8"))
            assert pull_data["status"] == "ok"

            code, _h, poll_res = _http_call(
                opener, f"{base}/api/v1/models/pull/status?job_id={pull_data['job_id']}"
            )
            assert code == 200
            assert json.loads(poll_res.decode("utf-8"))["status"] == "ok"

        with patch.object(
            daemon.service.qwen_engine,
            "warm_load",
            return_value={"status": "ok", "warm": True, "loaded_alias": "1.7b-base"},
        ):
            code, _h, ld_res = _http_call(
                opener,
                f"{base}/api/v1/models/load",
                method="POST",
                body={"engine": "qwen3", "model_id": "1.7b-base"},
            )
            assert code == 200
            assert json.loads(ld_res.decode("utf-8"))["loaded_alias"] == "1.7b-base"

        code, _h, unld_res = _http_call(
            opener, f"{base}/api/v1/models/unload", method="POST", body={"engine": "all"}
        )
        assert code == 200
        assert json.loads(unld_res.decode("utf-8"))["status"] == "ok"

        with patch("speech_mcp.daemon.request_model_manager_reclaim", return_value={"status": "dry_run", "reclaimable_mb": 2048}):
            code, _h, rec_res = _http_call(
                opener, f"{base}/api/v1/vram/reclaim", method="POST", body={"dry_run": True}
            )
            assert code == 200
            assert json.loads(rec_res.decode("utf-8"))["reclaimable_mb"] == 2048

        # Settings update ignores sensitive daemon_token field
        orig_tok = store.load_settings().daemon_token
        code, _h, set_res = _http_call(
            opener,
            f"{base}/api/v1/settings",
            method="POST",
            body={"default_speed": 1.15, "muted": True, "daemon_token": "hijack_attempt"},
        )
        assert code == 200
        set_data = json.loads(set_res.decode("utf-8"))["settings"]
        assert set_data["default_speed"] == 1.15
        assert set_data["muted"] is True
        assert "daemon_token" not in set_data
        assert store.load_settings().daemon_token == orig_tok

        # LAN path safety check
        hosting.set_hosting_mode(mode="intranet", require_auth=True, state_dir=store.config_dir, sync_server_manager=False)
        tok = hosting.get_effective_bearer_token(store.config_dir)
        lan_hdrs = {"X-Forwarded-For": "192.168.12.77", "Authorization": f"Bearer {tok}"}
        code, _h, _ = _http_call(
            opener,
            f"{base}/generate",
            method="POST",
            body={"text": "LAN arbitrary path check", "ref_audio": "C:/Windows/win.ini"},
            headers=lan_hdrs,
        )
        assert code == 400

        # Delete reference clips
        code, _h, _ = _http_call(opener, f"{base}/api/v1/reference/{ref_fname}", method="DELETE")
        assert code == 200
        code, _h, _ = _http_call(opener, f"{base}/api/v1/reference/{ref_fname2}", method="DELETE")
        assert code == 200
    finally:
        daemon.shutdown()
