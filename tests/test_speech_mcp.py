"""Unit and integration tests for Roshi's Speech MCP."""

from __future__ import annotations

import datetime as dt
import json
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

import numpy as np

from speech_mcp.audio_out import load_audio_file, prepend_chime, resample_linear, save_audio_file
from speech_mcp.chimes import CHIME_PATTERNS, synthesize_chime
from speech_mcp.config import ConfigStore, SpeechSettings, VoiceProfile
from speech_mcp.daemon import SpeechTriggerDaemon
from speech_mcp.engines import SpeechService, SynthesisResult, clean_for_speech, chunk_text
from speech_mcp.hooks import build_antigravity_hooks_json, get_external_trigger_snippets, handle_hook_payload
from speech_mcp import roshi_ecosystem


class TestTextAndChimes(unittest.TestCase):
    def test_clean_for_speech_strips_markdown_and_code(self) -> None:
        raw = "## Build Done!\nCheck [the report](https://example.com) in `C:\\Users\\example\\app\\main.py`.\n```python\nprint(1)\n```\n**All tests passed.**"
        cleaned = clean_for_speech(raw)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("https://", cleaned)
        self.assertNotIn("**", cleaned)
        self.assertIn("Build Done!", cleaned)
        self.assertIn("the report", cleaned)
        self.assertIn("main.py", cleaned)
        self.assertIn("All tests passed.", cleaned)

    def test_chunk_text_splits_long_sentences(self) -> None:
        text = " ".join(f"Sentence number {i} is here." for i in range(40))
        chunks = chunk_text(text, max_chunk_chars=200)
        self.assertGreater(len(chunks), 3)
        for c in chunks:
            self.assertLessEqual(len(c), 200)

    def test_chimes_render_valid_float32_audio(self) -> None:
        for name in CHIME_PATTERNS:
            wav = synthesize_chime(name, sample_rate=24000)
            self.assertEqual(wav.dtype, np.float32)
            self.assertGreater(wav.size, 1000)
            self.assertLessEqual(float(np.max(np.abs(wav))), 1.0)
        self.assertEqual(synthesize_chime("none").size, 0)

    def test_audio_roundtrip_wav_and_prepend_chime(self) -> None:
        tone = np.zeros(4800, dtype=np.float32)
        combined = prepend_chime(tone, 24000, "ping")
        self.assertGreater(combined.size, tone.size)
        resampled = resample_linear(combined, 24000, 16000)
        self.assertGreater(resampled.size, 1000)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "test.wav"
            info = save_audio_file(combined, 24000, out, audio_format="wav")
            self.assertEqual(info["format"], "wav")
            loaded, sr = load_audio_file(out)
            self.assertEqual(sr, 24000)
            self.assertEqual(loaded.shape[0], combined.shape[0])


class TestConfigAndSuppression(unittest.TestCase):
    def test_quiet_hours_overnight_and_daytime(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ConfigStore(config_dir=td)
            s = SpeechSettings(quiet_hours="23:00-07:00", quiet_hours_allow_urgent=True)
            self.assertTrue(store.is_quiet_hours(s, now=dt.datetime(2026, 12, 4, 23, 30)))
            self.assertTrue(store.is_quiet_hours(s, now=dt.datetime(2026, 12, 4, 3, 15)))
            self.assertFalse(store.is_quiet_hours(s, now=dt.datetime(2026, 12, 4, 14, 0)))

            # Normal suppressed during quiet hours, urgent allowed
            with patch.object(store, "is_quiet_hours", return_value=True):
                sup, reason = store.should_suppress(priority="normal", settings=s)
                self.assertTrue(sup)
                self.assertIn("quiet_hours", reason)
                sup_u, _ = store.should_suppress(priority="urgent", settings=s)
                self.assertFalse(sup_u)

    def test_cooldown_dedupe_and_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ConfigStore(config_dir=td)
            s = store.update_settings(cooldown_seconds=5.0)
            sup1, _ = store.should_suppress(dedupe_key="ev1", settings=s)
            sup2, reason2 = store.should_suppress(dedupe_key="ev1", settings=s)
            self.assertFalse(sup1)
            self.assertTrue(sup2)
            self.assertIn("cooldown", reason2)

            store.save_profile(VoiceProfile(name="myclone", engine="qwen3", profile="clone", ref_audio="sample.wav"))
            self.assertIn("myclone", store.list_profiles())
            self.assertIn("magpie-aria", store.list_profiles())
            self.assertTrue(store.delete_profile("myclone"))
            self.assertNotIn("myclone", store.list_profiles())


class TestHooksAndDaemon(unittest.TestCase):
    def test_hook_payload_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ConfigStore(config_dir=td)
            store.update_settings(hook_enabled=True, hook_events=["ask_question", "stop_done", "stop_error"])

            with patch("speech_mcp.hooks._spawn_nonblocking_notify") as mock_notify:
                out_pre = handle_hook_payload(
                    {
                        "hookEventName": "PreToolUse",
                        "toolCall": {
                            "name": "ask_question",
                            "args": {"questions": [{"question": "Deploy to production?"}]},
                        },
                    },
                    config=store,
                )
                self.assertEqual(out_pre, {"decision": "allow"})
                mock_notify.assert_called_once()
                self.assertEqual(mock_notify.call_args.args[0], "question")
                self.assertIn("Deploy to production?", mock_notify.call_args.args[1])

            with patch("speech_mcp.hooks._spawn_nonblocking_notify") as mock_notify:
                out_stop = handle_hook_payload(
                    {"hookEventName": "Stop", "terminationReason": "NO_TOOL_CALL", "fullyIdle": True},
                    config=store,
                )
                self.assertEqual(out_stop, {})
                mock_notify.assert_called_once()
                self.assertEqual(mock_notify.call_args.args[0], "done")

            hooks_doc = build_antigravity_hooks_json(enabled=True)
            self.assertIn("roshi-speech-attention", hooks_doc)

    def test_daemon_http_and_openai_endpoint_and_inbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ConfigStore(config_dir=Path(td) / "cfg")
            svc = SpeechService(config_store=store)
            fake_samples = synthesize_chime("ping", sample_rate=24000)

            def fake_synth(*args, **kwargs):
                return SynthesisResult(
                    samples=fake_samples,
                    sample_rate=24000,
                    engine="kokoro",
                    profile="fast",
                    voice="af_heart",
                    model="fake-kokoro",
                    synthesis_seconds=0.01,
                    duration_seconds=0.2,
                )

            svc.synthesize = fake_synth  # type: ignore[method-assign]
            svc.player._play_now = lambda item: None  # type: ignore[method-assign]

            inbox_dir = Path(td) / "inbox"
            daemon = SpeechTriggerDaemon(host="127.0.0.1", port=0, watch_dir=inbox_dir, service=svc)
            t = threading.Thread(target=daemon.serve_forever, daemon=True)
            t.start()
            # Wait until daemon bound an ephemeral port
            for _ in range(40):
                if daemon.port != 0 and store.daemon_info_path.exists():
                    break
                time.sleep(0.05)

            base = f"http://127.0.0.1:{daemon.port}"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                # 1. /health
                with opener.open(f"{base}/health", timeout=3) as resp:
                    health = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(health["status"], "ok")
                    self.assertEqual(health["url"], "https://roshi.speech.local")
                    self.assertEqual(health["local_hostname"], "roshi.speech.local")

                # 2. /speak
                req = urllib.request.Request(
                    f"{base}/speak",
                    data=json.dumps({"text": "Hello from test", "wait": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as resp:
                    spoken = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(spoken["spoken"])

                # 3. OpenAI-compatible /v1/audio/speech
                req_oai = urllib.request.Request(
                    f"{base}/v1/audio/speech",
                    data=json.dumps({"model": "tts-1", "input": "Testing OpenAI API", "voice": "nova", "response_format": "wav"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_oai, timeout=5) as resp:
                    audio_bytes = resp.read()
                    self.assertTrue(audio_bytes.startswith(b"RIFF"))

                # 4. Drop-folder inbox watcher
                (inbox_dir / "alert.txt").write_text("Drop folder trigger works!", encoding="utf-8")
                for _ in range(30):
                    if daemon.inbox.processed_count >= 1:
                        break
                    time.sleep(0.1)
                self.assertGreaterEqual(daemon.inbox.processed_count, 1)
            finally:
                daemon.shutdown()

    def test_canonical_https_urls_and_local_ca_fallback(self) -> None:
        self.assertEqual(roshi_ecosystem.SERVER_MANAGER_URL, "https://roshi.servers.local")
        self.assertEqual(roshi_ecosystem.MODEL_MANAGER_URL, "https://roshi.models.local")
        self.assertEqual(roshi_ecosystem.AGENT_BOARD_URL, "https://roshi.board.local")
        self.assertEqual(roshi_ecosystem.SPEECH_DAEMON_URL, "https://roshi.speech.local")
        self.assertEqual(roshi_ecosystem.ENVIRONMENT_URL, "https://roshi.env.local")

        # External trigger snippets must expose canonical HTTPS URL, never raw 127.0.0.1:8765
        snippets = get_external_trigger_snippets()
        self.assertEqual(snippets["daemon_url"], "https://roshi.speech.local")
        self.assertIn("https://roshi.speech.local/notify", snippets["powershell_http"])
        self.assertIn("https://roshi.speech.local/speak", snippets["curl_http"])
        self.assertEqual(snippets["openai_compatible_tts"]["endpoint"], "https://roshi.speech.local/v1/audio/speech")
        self.assertNotIn("http://127.0.0.1:8765", json.dumps(snippets))

        # Silent loopback HTTP fallback maps canonical .local URLs only
        self.assertEqual(
            roshi_ecosystem._fallback_loopback_url("https://roshi.servers.local/api/v1/health"),
            "http://127.0.0.1:8790/api/v1/health",
        )
        self.assertEqual(
            roshi_ecosystem._fallback_loopback_url("https://roshi.speech.local/health"),
            "http://127.0.0.1:8765/health",
        )
        self.assertIsNone(roshi_ecosystem._fallback_loopback_url("https://example.com/health"))

        # Local opener bypasses proxies (no active ProxyHandler) and has HTTPSHandler configured
        opener = roshi_ecosystem.get_local_opener()
        self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in opener.handlers))
        self.assertTrue(any(isinstance(h, urllib.request.HTTPSHandler) for h in opener.handlers))


if __name__ == "__main__":
    unittest.main()
