"""WAI-ARIA, keyboard navigation, responsive overflow, and auto-locale tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from speech_mcp import lan_share, studio_ui

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"
HTML_PAGES = (
    "index.html",
    "engines.html",
    "triggers.html",
    "privacy.html",
    "tools.html",
    "cli.html",
)


def _extract_script_blocks(html_text: str) -> list[str]:
    return re.findall(r"<script[^>]*>(.*?)</script>", html_text, flags=re.S | re.I)


def test_site_pages_have_skip_links_landmarks_and_i18n_hooks() -> None:
    for name in HTML_PAGES:
        text = (SITE_DIR / name).read_text(encoding="utf-8")
        assert 'class="skip-link" href="#main-content"' in text, f"{name} missing skip-link"
        assert '<main id="main-content" tabindex="-1">' in text, f"{name} missing main landmark"
        assert 'data-i18n="menu_btn"' in text, f"{name} missing menu_btn i18n key"
        assert 'data-i18n="nav_overview"' in text, f"{name} missing nav_overview i18n key"
        assert 'src="app.js"' in text, f"{name} missing app.js script"


def test_index_install_tabs_and_tools_accessibility() -> None:
    index_text = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Install methods"' in index_text
    for key in ("win", "uvx", "codex", "http"):
        assert f'id="tab-{key}"' in index_text
        assert f'aria-controls="panel-{key}"' in index_text
        assert f'id="panel-{key}" role="tabpanel" aria-labelledby="tab-{key}"' in index_text

    tools_text = (SITE_DIR / "tools.html").read_text(encoding="utf-8")
    assert '<label for="tool-filter"' in tools_text
    assert 'id="filter-status" class="sr-only" role="status" aria-live="polite"' in tools_text
    assert '<div tabindex="0" role="region" aria-labelledby="tools-caption" class="table-wrapper">' in tools_text


def test_site_css_has_skip_link_focus_overflow_and_rtl_rules() -> None:
    css = (SITE_DIR / "styles.css").read_text(encoding="utf-8")
    for token in (
        ":focus-visible",
        ".skip-link",
        ".sr-only",
        ".site-lang-select",
        ".table-wrapper",
        "overflow-wrap: anywhere;",
        "min-width: 0;",
        "max-inline-size: 100%;",
        "text-align: start;",
    ):
        assert token in css, f"Missing CSS safeguard: {token}"


def test_site_app_js_uses_no_innerhtml_and_supports_10_locales(tmp_path: Path) -> None:
    app_js = (SITE_DIR / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in app_js
    assert "navigator.languages" in app_js
    assert "Intl.Locale" in app_js
    assert "ArrowRight" in app_js and "ArrowLeft" in app_js

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed")

    syntax = subprocess.run([node, "--check", str(SITE_DIR / "app.js")], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr

    probe = tmp_path / "probe_i18n.js"
    probe.write_text(
        "const fs = require('fs');\n"
        "global.window = { location: { search: '' }, localStorage: { getItem: () => null, setItem: () => {} }, setTimeout };\n"
        "global.navigator = { languages: ['es-MX', 'en-US'], language: 'es-MX' };\n"
        "global.document = {\n"
        "  documentElement: { lang: 'en', dir: 'ltr' },\n"
        "  addEventListener: () => {},\n"
        "  querySelector: () => null,\n"
        "  querySelectorAll: () => [],\n"
        "  getElementById: () => null,\n"
        "  createElement: () => ({ setAttribute: () => {}, appendChild: () => {}, addEventListener: () => {} }),\n"
        "};\n"
        f"eval(fs.readFileSync({json.dumps(str(SITE_DIR / 'app.js'))}, 'utf8'));\n"
        "const i18n = global.window.RoshiSpeechSiteI18n;\n"
        "if (i18n.locales.length !== 10) throw new Error('expected 10 locales, got ' + i18n.locales.length);\n"
        "if (i18n.resolveLocale(['es-MX', 'en']) !== 'es') throw new Error('es-MX mismatch');\n"
        "if (i18n.resolveLocale(['zh-TW']) !== 'zh-Hans') throw new Error('zh-TW mismatch');\n"
        "if (i18n.resolveLocale(['ar-SA']) !== 'ar') throw new Error('ar-SA mismatch');\n"
        "i18n.applyLocale('ar', false);\n"
        "if (global.document.documentElement.dir !== 'rtl') throw new Error('rtl mismatch');\n"
        "console.log(JSON.stringify(i18n.locales));\n",
        encoding="utf-8",
    )
    res = subprocess.run([node, str(probe)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout.strip()) == [
        "en", "es", "zh-Hans", "hi", "ar", "pt", "fr", "ja", "ko", "de"
    ]


def test_studio_and_pairing_templates_have_landmarks_locale_init_and_valid_scripts(tmp_path: Path) -> None:
    studio_html = studio_ui.build_speech_dashboard_html()
    pairing_html = lan_share.render_lan_signin_gate_html(
        "Roshi Speech", canonical_hostname="roshi.speech.local"
    ).decode("utf-8")

    assert 'class="skip-link" href="#main-studio"' in studio_html
    assert 'id="main-studio" tabindex="-1"' in studio_html
    assert "syncStudioDocumentLocale" in studio_html
    assert "Intl.Locale" in studio_html

    assert 'class="skip-link" href="#main-content"' in pairing_html
    assert '<main id="main-content" tabindex="-1" class="card">' in pairing_html
    assert 'role="alert" aria-live="assertive"' in pairing_html
    assert "syncPairingDocumentLocale" in pairing_html
    assert "Intl.Locale" in pairing_html

    node = shutil.which("node")
    if node:
        for idx, block in enumerate(_extract_script_blocks(studio_html + "\n" + pairing_html)):
            script_file = tmp_path / f"ui_block_{idx}.js"
            script_file.write_text(block, encoding="utf-8")
            chk = subprocess.run([node, "--check", str(script_file)], capture_output=True, text=True)
            assert chk.returncode == 0, f"Script block {idx} failed node --check: {chk.stderr}"
