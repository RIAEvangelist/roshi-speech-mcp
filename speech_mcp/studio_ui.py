"""Interactive Speech Generation Studio HTML/CSS/JS UI for Roshi's Speech MCP.

Served at canonical `https://roshi.speech.local/` with:
  - 58px Sanctuary icon rail + 3-column resizable/minimizable Studio grid (`100dvh`, zero outer scroll)
  - Theater Mode (`T`) and Immersive Fullscreen (`F` + `fullscreenchange`)
  - Available Models & Engines panel (Kokoro-82M FP32/FP16/INT8, NVIDIA Magpie 357M,
    Qwen3-TTS 1.7B/0.6B CustomVoice/Base/VoiceDesign, OS Instant) with Pull, Warm Load,
    Unload GPU VRAM, and live Roshi Model Manager (`https://roshi.models.local/`) coordination
  - Voices & Profiles browser (50+ Kokoro voices + interactive weighted blender, Magpie,
    Qwen3 speakers, saved named profiles CRUD, one-click browser audition)
  - Interactive Speech Generation Studio (Standard/Fast, Studio Quality instruct, Voice Design,
    and Voice Cloning with drag-and-drop/mic ref_audio, waveform preview, optional ref_text,
    optional Roshi Transcription MCP auto-transcribe, and Save as Cloned Profile)
  - Generated Audio Waveform Player + History (`~/RoshiSpeech/generated/`)
  - Hosting & Intranet (LAN) Bearer-auth toggle + Offline QR widget + Desktop App installer
  - Zen Mokugyo & Mallet Loader (`/assets/mokugyo.png`, `/assets/mokugyo-mallet.png`)
"""

from __future__ import annotations

from .desktop_app import APP_CANONICAL_URL, APP_NAME, render_app_install_widget

_STUDIO_CSS = r"""
  :root {
    --bg: #08101c;
    --panel: rgba(15, 27, 46, 0.94);
    --panel-solid: #0f1b2e;
    --card: #132238;
    --card-hover: #182c48;
    --line: rgba(148, 163, 184, 0.18);
    --line-strong: rgba(212, 168, 83, 0.36);
    --gold: #d4a853;
    --gold-bright: #f2cc7c;
    --gold-soft: rgba(212, 168, 83, 0.16);
    --cyan: #38bdf8;
    --cyan-soft: rgba(56, 189, 248, 0.15);
    --ok: #34d399;
    --ok-soft: rgba(52, 211, 153, 0.14);
    --warn: #f59e0b;
    --warn-soft: rgba(245, 158, 11, 0.14);
    --danger: #f87171;
    --danger-soft: rgba(248, 113, 113, 0.14);
    --text: #e6eef8;
    --muted: #93a7c2;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --sans: "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
    --left-pane-w: 288px;
    --right-pane-w: 318px;
  }

  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; color-scheme: dark; }
  body {
    font-family: var(--sans);
    accent-color: var(--gold);
    background:
      radial-gradient(ellipse at 16% 6%, rgba(56, 189, 248, 0.10), transparent 46%),
      radial-gradient(ellipse at 86% 90%, rgba(212, 168, 83, 0.09), transparent 46%),
      var(--bg);
    color: var(--text);
    overflow: hidden;
  }

  * { scrollbar-width: thin; scrollbar-color: rgba(147, 167, 194, 0.34) transparent; }
  @supports not (scrollbar-color: auto) {
    *::-webkit-scrollbar { width: 8px; height: 8px; }
    *::-webkit-scrollbar-thumb { background: rgba(147, 167, 194, 0.28); border-radius: 999px; }
  }

  a { color: var(--cyan); text-decoration: none; }
  a:hover { text-decoration: underline; }
  a:focus-visible, button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible, [tabindex]:focus-visible {
    outline: 2px solid var(--cyan); outline-offset: 2px;
  }
  .skip-link {
    position: fixed; inset-block-start: -120px; inset-inline-start: 14px; z-index: 980;
    padding: 8px 14px; border-radius: 8px; background: var(--cyan); color: #06101c;
    font-weight: 700; font-size: 0.84rem; text-decoration: none;
  }
  .skip-link:focus, .skip-link:focus-visible { inset-block-start: 14px; }
  .card { min-width: 0; max-inline-size: 100%; overflow-wrap: break-word; }
  code, pre { font-family: var(--mono); }
  code { font-size: 12px; color: var(--cyan); overflow-wrap: anywhere; }
  pre {
    margin: 0; background: #060c16; border: 1px solid var(--border, var(--line)); border-radius: 8px;
    padding: 10px; font-size: 11.5px; color: #c7ebff; overflow-x: auto; max-inline-size: 100%;
    white-space: pre-wrap; word-break: break-word;
  }
  pre code { overflow-wrap: normal; }

  .visually-hidden:where(:not(:focus-within, :active)) {
    position: absolute !important; clip-path: inset(50%) !important; overflow: hidden !important;
    width: 1px !important; height: 1px !important; margin: -1px !important; padding: 0 !important;
    border: 0 !important; white-space: nowrap !important;
  }

  button, input, select, textarea { font-family: inherit; color: inherit; }
  button {
    cursor: pointer; border: 1px solid var(--line); background: rgba(19, 34, 56, 0.9);
    border-radius: 8px; padding: 6px 11px; font-size: 0.81rem; font-weight: 600;
    transition: border-color 120ms, background 120ms; min-height: 30px;
    display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  }
  button:hover:not(:disabled) { border-color: rgba(56, 189, 248, 0.6); background: rgba(26, 48, 78, 0.95); }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  :where(button, input, select, textarea, a, [tabindex]):focus-visible {
    outline: 2px solid var(--cyan); outline-offset: 2px;
  }

  .btn-gold {
    background: linear-gradient(135deg, #d4a853, #b5842e); color: #08101c;
    border-color: #f0d08a; font-weight: 700;
  }
  .btn-gold:hover:not(:disabled) { background: linear-gradient(135deg, #ecc36d, #c69238); color: #08101c; border-color: #fde68a; }
  .btn-cyan { background: var(--cyan-soft); color: #bae6fd; border-color: rgba(56, 189, 248, 0.45); }
  .btn-cyan:hover:not(:disabled) { background: rgba(56, 189, 248, 0.24); border-color: var(--cyan); }
  .btn-ok { background: var(--ok-soft); color: #a7f3d0; border-color: rgba(52, 211, 153, 0.45); }
  .btn-danger { background: var(--danger-soft); color: #fecaca; border-color: rgba(248, 113, 113, 0.45); }
  .btn-sm { padding: 4px 8px; font-size: 0.74rem; min-height: 26px; border-radius: 7px; }
  button[aria-pressed="true"], button.is-active {
    border-color: var(--cyan); background: rgba(56, 189, 248, 0.20); color: #fff;
  }

  input[type="text"], input[type="search"], input[type="number"], select, textarea {
    background: rgba(7, 14, 26, 0.88); border: 1px solid var(--line); border-radius: 8px;
    padding: 7px 10px; font-size: 0.83rem; width: 100%; color: var(--text);
  }
  textarea { resize: vertical; line-height: 1.48; }
  label { font-size: 0.76rem; font-weight: 600; color: var(--muted); }

  /* Brand-consistent range slider with fallback track fill */
  input[type="range"].studio-range {
    --slider-track-size: 6px;
    --slider-thumb-size: 16px;
    --slider-track-color: rgba(148, 163, 184, 0.25);
    --slider-fill-color: var(--gold);
    --slider-thumb-color: var(--gold-bright);
    --slider-progress: 50%;
    appearance: none; -webkit-appearance: none;
    inline-size: 100%; block-size: 28px; margin: 0; padding: 0; border: 0; background: transparent; cursor: pointer;
  }
  input[type="range"].studio-range::-webkit-slider-runnable-track {
    block-size: var(--slider-track-size); border-radius: 999px;
    background: linear-gradient(to right, var(--slider-fill-color) var(--slider-progress), var(--slider-track-color) var(--slider-progress));
  }
  input[type="range"].studio-range::-webkit-slider-thumb {
    -webkit-appearance: none; appearance: none;
    inline-size: var(--slider-thumb-size); block-size: var(--slider-thumb-size);
    margin-block-start: calc((var(--slider-track-size) - var(--slider-thumb-size)) / 2);
    border-radius: 50%; background: var(--slider-thumb-color); border: 2px solid #08101c;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.5);
  }
  input[type="range"].studio-range::-moz-range-track {
    block-size: var(--slider-track-size); border-radius: 999px; background: var(--slider-track-color);
  }
  input[type="range"].studio-range::-moz-range-progress {
    block-size: var(--slider-track-size); border-radius: 999px; background: var(--slider-fill-color);
  }
  input[type="range"].studio-range::-moz-range-thumb {
    inline-size: var(--slider-thumb-size); block-size: var(--slider-thumb-size);
    border-radius: 50%; background: var(--slider-thumb-color); border: 2px solid #08101c;
  }

  .badge {
    display: inline-flex; align-items: center; gap: 5px; padding: 2px 9px;
    border-radius: 999px; font-size: 0.71rem; font-weight: 700; white-space: nowrap;
    border: 1px solid var(--line); background: rgba(19, 34, 56, 0.78); color: var(--muted);
  }
  .badge-ok { color: var(--ok); border-color: rgba(52, 211, 153, 0.42); background: var(--ok-soft); }
  .badge-cyan { color: var(--cyan); border-color: rgba(56, 189, 248, 0.42); background: var(--cyan-soft); }
  .badge-gold { color: var(--gold-bright); border-color: rgba(212, 168, 83, 0.48); background: var(--gold-soft); }
  .badge-warn { color: var(--warn); border-color: rgba(245, 158, 11, 0.45); background: var(--warn-soft); }
  .badge-danger { color: var(--danger); border-color: rgba(248, 113, 113, 0.45); background: var(--danger-soft); }

  /* Full-viewport app shell */
  .app-shell { display: flex; height: 100dvh; width: 100%; overflow: hidden; }

  /* 58px Sanctuary Icon Rail */
  .icon-rail {
    width: 58px; flex: 0 0 58px; display: flex; flex-direction: column; align-items: center;
    padding: 10px 6px; gap: 8px; background: rgba(6, 12, 22, 0.96);
    border-right: 1px solid var(--line); z-index: 20;
  }
  .rail-brand {
    width: 40px; height: 40px; border-radius: 10px; display: flex; align-items: center;
    justify-content: center; margin-bottom: 4px; background: rgba(19, 34, 56, 0.75);
    border: 1px solid rgba(212, 168, 83, 0.36);
  }
  .rail-brand img { width: 30px; height: 30px; object-fit: contain; display: block; }
  .rail-nav-list { display: flex; flex-direction: column; align-items: center; gap: 6px; width: 100%; }
  .rail-btn {
    width: 44px; height: 44px; padding: 3px 2px; border-radius: 10px; flex-direction: column;
    gap: 2px; border: 1px solid transparent; background: transparent; color: var(--muted);
    font-size: 0.60rem; font-weight: 700; min-height: 42px;
  }
  .rail-btn svg { width: 18px; height: 18px; flex: none; }
  .rail-btn:hover { background: rgba(56, 189, 248, 0.12); color: var(--text); border-color: transparent; }
  .rail-btn.active { background: rgba(212, 168, 83, 0.18); color: var(--gold-bright); border-color: rgba(212, 168, 83, 0.45); }
  .rail-spacer { flex: 1; }
  .rail-dot { width: 9px; height: 9px; border-radius: 50%; background: var(--ok); box-shadow: 0 0 8px var(--ok); }

  .main-stage { flex: 1 1 auto; min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }

  /* Workspace Header Bar */
  .studio-topbar {
    flex: 0 0 auto; display: flex; align-items: center; justify-content: space-between;
    gap: 8px; padding: 6px 12px; border-bottom: 1px solid var(--line);
    background: rgba(11, 21, 36, 0.95); min-height: 44px; flex-wrap: wrap;
  }
  .topbar-left { display: flex; align-items: center; gap: 7px; min-width: 0; flex: 1 1 auto; flex-wrap: wrap; }
  .topbar-title { margin: 0; font-size: 0.94rem; font-weight: 800; color: var(--gold-bright); white-space: nowrap; }
  .topbar-controls { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
  #topbar-install-slot { display: inline-flex; align-items: center; }
  #topbar-install-slot .roshi-app-pill {
    position: static !important; bottom: auto !important; left: auto !important; z-index: auto !important;
    padding: 4px 8px !important; font-size: 0.72rem !important; min-height: 26px !important;
    border-radius: 7px !important; box-shadow: none !important; gap: 4px !important;
  }
  #topbar-install-slot .roshi-app-pill img { width: 14px !important; height: 14px !important; }

  .view-panel { display: none; flex: 1 1 auto; min-height: 0; flex-direction: column; overflow: hidden; }
  .view-panel.active { display: flex; }

  /* 3-Column Resizable Studio Grid */
  .studio-grid {
    flex: 1 1 auto; min-height: 0; display: grid;
    grid-template-columns: var(--left-pane-w) 6px minmax(0, 1fr) 6px var(--right-pane-w);
    grid-template-rows: minmax(0, 1fr); overflow: hidden; position: relative;
  }
  .studio-grid > .left-rail { grid-column: 1; grid-row: 1; }
  .studio-grid > #resizer-left { grid-column: 2; grid-row: 1; }
  .studio-grid > .studio-center { grid-column: 3; grid-row: 1; }
  .studio-grid > #resizer-right { grid-column: 4; grid-row: 1; }
  .studio-grid > .right-rail { grid-column: 5; grid-row: 1; }

  .studio-grid[data-left-collapsed="true"] { grid-template-columns: 0px 0px minmax(0, 1fr) 6px var(--right-pane-w); }
  .studio-grid[data-right-collapsed="true"] { grid-template-columns: var(--left-pane-w) 6px minmax(0, 1fr) 0px 0px; }
  .studio-grid[data-left-collapsed="true"][data-right-collapsed="true"],
  body[data-view-mode="theater"] .studio-grid,
  body[data-view-mode="immersive"] .studio-grid {
    grid-template-columns: 0px 0px minmax(0, 1fr) 0px 0px;
  }
  .studio-grid[data-left-collapsed="true"] .left-rail,
  .studio-grid[data-left-collapsed="true"] #resizer-left,
  body[data-view-mode="theater"] .left-rail,
  body[data-view-mode="theater"] #resizer-left,
  body[data-view-mode="immersive"] .left-rail,
  body[data-view-mode="immersive"] #resizer-left { display: none; }

  .studio-grid[data-right-collapsed="true"] .right-rail,
  .studio-grid[data-right-collapsed="true"] #resizer-right,
  body[data-view-mode="theater"] .right-rail,
  body[data-view-mode="theater"] #resizer-right,
  body[data-view-mode="immersive"] .right-rail,
  body[data-view-mode="immersive"] #resizer-right { display: none; }

  body[data-view-mode="immersive"] .icon-rail { display: none; }
  body[data-view-mode="immersive"] .studio-topbar { padding: 5px 12px; }

  .pane-resizer {
    position: relative; cursor: col-resize; background: transparent; user-select: none; touch-action: none;
  }
  .pane-resizer::after {
    content: ""; position: absolute; top: 0; bottom: 0; left: 2px; width: 2px;
    background: var(--line); transition: background 120ms, width 120ms;
  }
  .pane-resizer:hover::after, .pane-resizer:focus-visible::after, .pane-resizer.dragging::after {
    background: var(--cyan); width: 3px; left: 1.5px;
  }
  body.is-resizing { cursor: col-resize; user-select: none; }

  .immersive-exit-pill {
    position: fixed; top: 10px; right: 16px; z-index: 950; display: none;
    background: rgba(8, 16, 28, 0.94); border: 1px solid var(--gold); color: var(--gold-bright);
    padding: 6px 12px; border-radius: 999px; font-size: 0.78rem; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.55);
  }
  body[data-view-mode="immersive"] .immersive-exit-pill { display: inline-flex; }

  /* Side Panes */
  .left-rail, .right-rail {
    display: flex; flex-direction: column; min-height: 0; background: rgba(11, 20, 35, 0.96);
    overflow: hidden;
  }
  .left-rail { border-right: 1px solid var(--line); }
  .right-rail { border-left: 1px solid var(--line); }

  .pane-head {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 9px 12px; border-bottom: 1px solid var(--line); flex: 0 0 auto;
    background: rgba(14, 25, 44, 0.92);
  }
  .pane-head h2 { margin: 0; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--gold); }
  .pane-scroll {
    flex: 1 1 auto; min-height: 0; overflow-y: auto; scrollbar-gutter: stable;
    overscroll-behavior: contain; padding: 10px 10px 24px; display: flex; flex-direction: column; gap: 10px;
  }

  /* Center Studio Workspace */
  .studio-center {
    display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden;
    background: rgba(8, 16, 28, 0.52);
  }
  .studio-scroll {
    flex: 1 1 auto; min-height: 0; overflow-y: auto; scrollbar-gutter: stable;
    overscroll-behavior: contain; padding: 12px 14px 16px; display: flex; flex-direction: column; gap: 10px;
  }
  .studio-footer {
    flex: 0 0 auto; border-top: 1px solid var(--line); background: rgba(11, 20, 35, 0.97);
    padding: 9px 14px 10px; display: flex; flex-direction: column; gap: 8px;
  }
  .studio-controls-grid {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 10px; align-items: end;
  }
  .studio-footer select, .studio-footer input[type="text"] { padding: 4px 8px; font-size: 0.78rem; }
  .studio-footer input[type="range"].studio-range { block-size: 22px; }
  .studio-cta-row {
    display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
    padding-top: 7px; border-top: 1px solid rgba(148, 163, 184, 0.14);
  }
  .page-scroll {
    flex: 1 1 auto; min-height: 0; overflow-y: auto; scrollbar-gutter: stable;
    overscroll-behavior: contain; padding: 18px 22px 28px;
  }
  .page-wrap { max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }

  .card {
    background: linear-gradient(145deg, rgba(15, 27, 46, 0.96), rgba(19, 34, 58, 0.93));
    border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px;
  }
  .card.compact { padding: 10px 12px; border-radius: 10px; }
  .card.intranet-on { border-color: rgba(56, 189, 248, 0.55); box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.16); }
  .card-head {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    flex-wrap: wrap; margin-bottom: 10px;
  }
  .card-head h2, .card-head h3 { margin: 0; font-size: 0.95rem; color: var(--gold-bright); }

  .box {
    background: rgba(8, 16, 28, 0.72); border: 1px solid var(--line); border-radius: 10px;
    padding: 10px 12px; font-size: 0.82rem;
  }
  .box-title {
    display: block; font-size: 0.70rem; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--cyan); margin-bottom: 6px; font-weight: 700;
  }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
  .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; }
  .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .row-between { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .field { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .muted { color: var(--muted); }
  .mono { font-family: var(--mono); }
  .hidden { display: none !important; }

  /* Accessible Mode Tabs */
  .tablist-bar {
    flex: 0 0 auto; display: flex; align-items: center; gap: 2px; padding: 0 10px;
    border-bottom: 1px solid var(--line); background: rgba(12, 22, 38, 0.94);
    overflow-x: auto; scrollbar-width: none;
  }
  .tablist-bar::-webkit-scrollbar { display: none; }
  [role="tab"] {
    position: relative; flex: none; background: transparent; border: 0; border-radius: 0;
    padding: 9px 10px; min-height: 38px; color: var(--muted); font-size: 0.79rem; font-weight: 600;
    white-space: nowrap;
  }
  [role="tab"]:hover { background: rgba(56, 189, 248, 0.07); color: var(--text); }
  [role="tab"][aria-selected="true"] { color: var(--gold-bright); }
  [role="tab"][aria-selected="true"]::after {
    content: ""; position: absolute; inset: auto 4px 0; border-block-end: 3px solid var(--gold);
  }
  .tab-panel-inner { display: flex; flex-direction: column; gap: 12px; }

  /* VRAM Meter Bar */
  .vram-bar-track {
    height: 8px; border-radius: 999px; background: rgba(8, 16, 28, 0.9);
    border: 1px solid var(--line); overflow: hidden; margin: 6px 0;
  }
  .vram-bar-fill {
    height: 100%; border-radius: 999px; transition: width 260ms ease;
    background: linear-gradient(90deg, var(--cyan), var(--gold));
  }

  /* Engine & Model Cards */
  .engine-card {
    background: rgba(12, 22, 38, 0.9); border: 1px solid var(--line); border-radius: 10px;
    padding: 9px 10px; display: flex; flex-direction: column; gap: 6px;
  }
  .engine-card.is-warm { border-color: rgba(52, 211, 153, 0.5); }
  .model-mini-row {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 6px 8px; border-radius: 8px; background: rgba(7, 14, 26, 0.72);
    border: 1px solid rgba(148, 163, 184, 0.12); font-size: 0.77rem;
  }
  .model-mini-row.is-loaded { border-color: rgba(52, 211, 153, 0.55); background: rgba(52, 211, 153, 0.08); }

  /* Profile & Voice Cards */
  .profile-item {
    display: flex; flex-direction: column; gap: 5px; padding: 8px 9px; border-radius: 9px;
    border: 1px solid var(--line); background: var(--card); transition: border-color 120ms, background 120ms;
  }
  .profile-item:hover { border-color: rgba(56, 189, 248, 0.45); background: var(--card-hover); }
  .profile-item.active { border-color: var(--gold); background: rgba(212, 168, 83, 0.11); }

  .voice-chip-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 6px;
    max-height: 180px; overflow-y: auto; padding-right: 4px;
  }
  .voice-chip {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 6px 8px; border-radius: 8px; border: 1px solid var(--line);
    background: rgba(8, 16, 28, 0.75); font-size: 0.78rem; cursor: pointer; text-align: left;
  }
  .voice-chip:hover { border-color: rgba(56, 189, 248, 0.5); }
  .voice-chip.selected { border-color: var(--gold); background: rgba(212, 168, 83, 0.15); color: var(--gold-bright); }

  .preset-pill {
    padding: 3px 9px; border-radius: 999px; font-size: 0.73rem; font-weight: 600; min-height: 24px;
    border: 1px solid var(--line); background: rgba(8, 16, 28, 0.8); color: var(--muted);
  }
  .preset-pill:hover { border-color: var(--gold); color: var(--gold-bright); }

  /* Dropzone & Cloning Panel */
  .clone-banner {
    padding: 9px 12px; border-radius: 10px;
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.11), rgba(212, 168, 83, 0.09));
    border: 1px solid rgba(56, 189, 248, 0.35); font-size: 0.80rem;
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .dropzone {
    border: 2px dashed rgba(212, 168, 83, 0.42); border-radius: 12px; padding: 14px;
    background: rgba(7, 14, 26, 0.72); text-align: center; transition: border-color 140ms, background 140ms;
    display: flex; flex-direction: column; align-items: center; gap: 8px;
  }
  .dropzone.drag-over { border-color: var(--cyan); background: rgba(56, 189, 248, 0.12); }

  /* Waveform Canvases */
  .wave-box {
    position: relative; height: 74px; border-radius: 10px;
    background: rgba(6, 12, 22, 0.94); border: 1px solid var(--line); overflow: hidden;
  }
  .wave-box.sm { height: 54px; }
  .wave-box canvas { display: block; width: 100%; height: 100%; cursor: pointer; }

  /* History Items */
  .history-item {
    display: flex; flex-direction: column; gap: 4px; padding: 8px 9px; border-radius: 9px;
    border: 1px solid var(--line); background: rgba(13, 24, 42, 0.88); cursor: pointer;
  }
  .history-item:hover { border-color: rgba(56, 189, 248, 0.5); }
  .history-item.active { border-color: var(--gold); background: rgba(212, 168, 83, 0.12); }

  /* Zen Mokugyo & Mallet Loader */
  .mokugyo-overlay {
    position: fixed; inset: 0; z-index: 920; background: rgba(4, 9, 18, 0.72);
    backdrop-filter: blur(5px); display: none; align-items: center; justify-content: center; padding: 18px;
  }
  .mokugyo-overlay.open { display: flex; }
  .mokugyo-card {
    background: linear-gradient(160deg, rgba(15, 27, 46, 0.98), rgba(9, 18, 32, 0.98));
    border: 1px solid rgba(212, 168, 83, 0.52); border-radius: 18px;
    padding: 22px 28px; min-width: 300px; max-width: 440px;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.7);
    display: flex; flex-direction: column; align-items: center; text-align: center; gap: 10px;
  }
  .mokugyo-stage { position: relative; width: 132px; height: 106px; flex-shrink: 0; }
  .mokugyo-img {
    position: absolute; left: 8px; bottom: 0; width: 86px; height: 86px; object-fit: contain;
    transform-origin: 50% 82%; animation: drumPulse 1.2s ease-in-out infinite;
    filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.55));
  }
  .mokugyo-mallet-img {
    position: absolute; left: 26px; top: 12px; width: 82px; height: auto; object-fit: contain;
    transform-origin: 92% 48%; animation: malletTap 1.2s cubic-bezier(0.45, 0.05, 0.55, 0.95) infinite;
    filter: drop-shadow(0 4px 10px rgba(0, 0, 0, 0.55)); pointer-events: none;
  }
  .mokugyo-svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
  .mokugyo-ripple { transform-origin: 44px 36px; animation: rippleOut 1.2s ease-out infinite; }
  .mokugyo-ripple-2 { transform-origin: 44px 36px; animation: rippleOut 1.2s ease-out 0.14s infinite; }
  @keyframes malletTap {
    0%, 100% { transform: rotate(20deg); }
    38% { transform: rotate(0deg); }
    45% { transform: rotate(-2deg); }
    68% { transform: rotate(15deg); }
  }
  @keyframes drumPulse {
    0%, 39%, 100% { transform: scale(1, 1); }
    45% { transform: scale(1.045, 0.96); }
    56% { transform: scale(0.99, 1.015); }
  }
  @keyframes rippleOut {
    0%, 39% { opacity: 0; transform: scale(0.4); }
    46% { opacity: 0.9; transform: scale(0.75); }
    95% { opacity: 0; transform: scale(1.9); }
    100% { opacity: 0; transform: scale(1.9); }
  }
  @media (prefers-reduced-motion: reduce) {
    .mokugyo-img, .mokugyo-mallet-img, .mokugyo-ripple, .mokugyo-ripple-2 { animation: none; }
  }
  .loader-caption { font-size: 0.92rem; font-weight: 700; color: var(--gold-bright); }
  .loader-sub { font-size: 0.78rem; color: var(--muted); }

  /* Native <dialog> Styling */
  dialog.studio-dialog {
    width: min(560px, 94vw); max-height: 88vh; overflow: auto;
    background: linear-gradient(175deg, #101f36 0%, #091322 100%);
    color: var(--text); border: 1px solid rgba(212, 168, 83, 0.55); border-radius: 16px;
    padding: 18px 20px; box-shadow: 0 28px 80px rgba(0, 0, 0, 0.78);
  }
  dialog.studio-dialog:modal { overscroll-behavior: contain; }
  dialog.studio-dialog::backdrop {
    background: rgba(4, 9, 18, 0.78); backdrop-filter: blur(6px);
    overflow: hidden; overscroll-behavior: contain;
  }
  .dlg-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
  .dlg-head h1, .dlg-head h2 { margin: 0; font-size: 1.04rem; color: var(--gold-bright); }

  /* Toast */
  .toast {
    position: fixed; bottom: 18px; right: 18px; z-index: 960;
    background: #102038; border: 1px solid var(--gold); color: var(--text);
    padding: 10px 15px; border-radius: 10px; font-size: 0.82rem; font-weight: 600;
    max-width: 420px; box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55);
  }
  .toast.err { border-color: var(--danger); color: #fecaca; }

  @media (max-width: 1120px) {
    .studio-grid { grid-template-columns: 260px 6px minmax(0, 1fr) 0px 0px; }
    .studio-grid .right-rail, .studio-grid #resizer-right { display: none; }
  }
  @media (max-width: 820px) {
    body { overflow-y: auto; }
    .app-shell { flex-direction: column; height: auto; min-height: 100dvh; overflow: visible; }
    .main-stage { overflow: visible; }
    .view-panel { overflow: visible; }
    .icon-rail {
      width: 100%; flex: none; flex-direction: row; height: auto;
      justify-content: space-between; border-right: none; border-bottom: 1px solid var(--line);
    }
    .rail-nav-list { flex-direction: row; justify-content: center; width: auto; }
    .rail-spacer { display: none; }
    .studio-grid { display: flex !important; flex-direction: column; overflow: visible; }
    .pane-resizer { display: none !important; }
    .studio-grid > .studio-center,
    .studio-grid > .left-rail,
    .studio-grid > .right-rail {
      grid-column: auto !important; grid-row: auto !important;
      width: 100% !important; min-width: 0; display: flex !important;
      overflow: visible;
    }
    .studio-grid > .studio-center { order: 1; }
    .studio-grid > .right-rail { order: 2; border-left: none; border-top: 1px solid var(--line); }
    .studio-grid > .left-rail { order: 3; border-right: none; border-top: 1px solid var(--line); }
    .studio-scroll, .pane-scroll, .page-scroll { overflow: visible; }
    .studio-controls-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 480px) {
    .studio-controls-grid { grid-template-columns: 1fr; }
    .topbar-left { flex-wrap: wrap; min-width: 0; }
  }
"""

_STUDIO_HTML_BODY = r"""
  <a class="skip-link" href="#main-studio">Skip to main content</a>
  <div class="app-shell">
    <nav class="icon-rail" aria-label="Studio sections">
      <div class="rail-brand" title="Roshi's Speech MCP">
        <img src="/assets/logo.png" alt="Roshi Speech MCP" onerror="this.style.display='none'" />
      </div>
      <div class="rail-nav-list" role="tablist" aria-label="Workspace views" aria-orientation="vertical">
        <button type="button" class="rail-btn active" id="nav-studio" data-view="studio" onclick="switchWorkspace('studio')" aria-label="Speech Studio">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/></svg>
          <span>Studio</span>
        </button>
        <button type="button" class="rail-btn" id="nav-models" data-view="models" onclick="switchWorkspace('models')" aria-label="Models and VRAM">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M15 2v2M9 2v2M15 20v2M9 20v2M2 9h2M2 15h2M20 9h2M20 15h2"/></svg>
          <span>Models</span>
        </button>
        <button type="button" class="rail-btn" id="nav-voices" data-view="voices" onclick="switchWorkspace('voices')" aria-label="Voices and Profiles">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>
          <span>Voices</span>
        </button>
        <button type="button" class="rail-btn" id="nav-hosting" data-view="hosting" onclick="switchWorkspace('hosting')" aria-label="Hosting and Settings">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="2" x2="22" y1="12" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>
          <span>Hosting</span>
        </button>
      </div>
      <div class="rail-spacer"></div>
      <span class="rail-dot" id="daemon-live-dot" title="Daemon Online"></span>
    </nav>

    <div class="main-stage">
      <header class="studio-topbar">
        <div class="topbar-left">
          <h1 class="topbar-title">Roshi's Speech MCP</h1>
          <a class="badge badge-cyan" href="https://roshi.speech.local/" target="_blank" rel="noopener">https://roshi.speech.local/</a>
          <span id="header-hosting-badge" class="badge badge-ok">LOCAL ONLY</span>
          <button type="button" class="btn-sm badge badge-gold" id="top-vram-pill" onclick="switchWorkspace('models')">GPU: Detecting...</button>
          <span id="top-warm-pill" class="badge">Engines: Checking...</span>
          <span id="voice-mute-badge" class="badge badge-ok">Ready</span>
        </div>
        <div class="topbar-controls">
          <button type="button" class="btn-sm" id="btn-layout-left" onclick="toggleLeftPane()" aria-pressed="true" title="Toggle Models &amp; Profiles Rail">Models</button>
          <button type="button" class="btn-sm" id="btn-layout-right" onclick="toggleRightPane()" aria-pressed="true" title="Toggle Player &amp; History Rail">Output</button>
          <button type="button" class="btn-sm" id="btn-layout-theater" onclick="toggleTheaterMode()" aria-pressed="false" title="Theater Mode (T)">Theater</button>
          <button type="button" class="btn-sm" id="btn-layout-fullscreen" onclick="toggleFullscreenMode()" aria-pressed="false" title="Fullscreen Mode (F)">Fullscreen</button>
          <button type="button" class="btn-sm btn-danger" onclick="stopHostPlayback()" title="Stop audio playback immediately">Stop</button>
          <button type="button" class="btn-sm btn-gold" onclick="loadAll()">Refresh</button>
          <span id="topbar-install-slot"></span>
        </div>
      </header>

      <button type="button" class="immersive-exit-pill" onclick="exitSpecialMode()">Exit Fullscreen (Esc / F)</button>

      <!-- VIEW 1: 3-Column Speech Generation Studio -->
      <section class="view-panel active" id="panel-studio" aria-label="Speech Generation Studio">
        <div class="studio-grid" id="studio-grid" data-left-collapsed="false" data-right-collapsed="false">
          <!-- Left Rail: Models, VRAM & Saved Profiles -->
          <aside class="left-rail" aria-label="Available models and saved voice profiles">
            <div class="pane-head">
              <h2>Models &amp; Profiles</h2>
              <div class="row">
                <button type="button" class="btn-sm" onclick="switchWorkspace('models')">All Models</button>
                <button type="button" class="btn-sm" onclick="toggleLeftPane()" aria-label="Collapse left panel">&laquo;</button>
              </div>
            </div>
            <div class="pane-scroll">
              <div class="box" id="left-vram-box">
                <div class="row-between">
                  <span class="box-title" style="margin:0;">GPU &amp; VRAM Status</span>
                  <a href="https://roshi.models.local/" target="_blank" rel="noopener" style="font-size:0.72rem;" id="left-mm-link">Model Manager</a>
                </div>
                <div id="left-vram-detail" class="muted" style="font-size:0.77rem;margin-top:4px;">Querying GPU...</div>
                <div class="vram-bar-track"><div class="vram-bar-fill" id="left-vram-fill" style="width:0%"></div></div>
                <div class="row" style="margin-top:6px;">
                  <button type="button" class="btn-sm btn-cyan" onclick="unloadQwenVram()">Unload Qwen3</button>
                  <button type="button" class="btn-sm" onclick="openVramModal()">Reclaim VRAM</button>
                </div>
              </div>

              <div class="field">
                <div class="row-between">
                  <span class="box-title" style="margin:0;">Speech Engines</span>
                  <button type="button" class="btn-sm" onclick="switchWorkspace('models')">Manage</button>
                </div>
                <div id="left-engines-list" style="display:flex;flex-direction:column;gap:7px;"></div>
              </div>

              <div class="field" style="margin-top:4px;">
                <div class="row-between">
                  <span class="box-title" style="margin:0;">Saved Voice Profiles</span>
                  <button type="button" class="btn-sm btn-gold" onclick="openProfileModal()">+ New</button>
                </div>
                <input type="search" id="left-profile-filter" aria-label="Filter saved voice profiles" placeholder="Filter profiles..." oninput="renderLeftProfiles()" />
                <div id="left-profiles-list" style="display:flex;flex-direction:column;gap:6px;margin-top:4px;"></div>
              </div>
            </div>
          </aside>

          <div class="pane-resizer" id="resizer-left" role="separator" aria-orientation="vertical" aria-label="Resize left panel" tabindex="0"></div>

          <!-- Center Stage: Composer & Synthesis Controls -->
          <main class="studio-center" id="main-studio" tabindex="-1">
            <div class="tablist-bar" role="tablist" aria-label="Synthesis mode" id="studio-mode-tablist">
              <button type="button" role="tab" id="tab-fast" aria-selected="true" data-mode="fast">Standard / Fast</button>
              <button type="button" role="tab" id="tab-quality" aria-selected="false" data-mode="quality">Studio Quality (Instruct)</button>
              <button type="button" role="tab" id="tab-design" aria-selected="false" data-mode="design">Voice Design</button>
              <button type="button" role="tab" id="tab-clone" aria-selected="false" data-mode="clone">Voice Cloning</button>
            </div>

            <div class="studio-scroll">
              <!-- Text Composer -->
              <div class="card">
                <div class="row-between" style="margin-bottom:8px;">
                  <label for="studio-text" style="font-size:0.86rem;color:var(--gold-bright);">Speech Script</label>
                  <div class="row">
                    <button type="button" class="preset-pill" onclick="fillSampleText('briefing')">Sample: Briefing</button>
                    <button type="button" class="preset-pill" onclick="fillSampleText('story')">Sample: Narration</button>
                    <button type="button" class="preset-pill" onclick="fillSampleText('clone')">Sample: Clone Test</button>
                    <button type="button" class="preset-pill" onclick="document.getElementById('studio-text').value='';updateTextStats();">Clear</button>
                  </div>
                </div>
                <textarea id="studio-text" rows="3" aria-describedby="studio-text-stats" placeholder="Type or paste what Roshi's Speech Studio should speak or save as an audio file...">Welcome to Roshi's Speech Studio. Every voice, style prompt, and voice clone runs 100% locally on your hardware.</textarea>
                <div class="row-between" style="margin-top:8px;">
                  <div id="studio-text-stats" class="muted mono" style="font-size:0.75rem;">0 chars &bull; ~0.0s estimated</div>
                  <label class="row" for="studio-clean-md" style="cursor:pointer;">
                    <input type="checkbox" id="studio-clean-md" onchange="updateTextStats()" />
                    <span>Clean Markdown / URLs / Code</span>
                  </label>
                </div>
              </div>

              <!-- Mode Panel 1: Standard / Fast -->
              <div id="tabpanel-fast" role="tabpanel" aria-labelledby="tab-fast">
                <div class="card tab-panel-inner">
                  <div class="row-between">
                    <div class="field" style="flex:1;">
                      <span class="box-title" style="margin-bottom:4px;">Fast / Native Engine</span>
                      <div class="row" id="fast-engine-pills">
                        <button type="button" class="btn-sm is-active" data-fast-engine="kokoro" onclick="selectFastEngine('kokoro')">Kokoro-82M ONNX</button>
                        <button type="button" class="btn-sm" data-fast-engine="magpie" onclick="selectFastEngine('magpie')">NVIDIA Magpie 357M (CUDA C++)</button>
                        <button type="button" class="btn-sm" data-fast-engine="instant" onclick="selectFastEngine('instant')">OS Instant</button>
                      </div>
                    </div>
                    <div class="field" id="kokoro-variant-wrap" style="min-width:155px;">
                      <label for="studio-kokoro-variant">Kokoro Precision</label>
                      <select id="studio-kokoro-variant">
                        <option value="auto">Auto (Best Installed)</option>
                        <option value="fp32">FP32 Full Quality</option>
                        <option value="fp16">FP16 Compact</option>
                        <option value="int8">INT8 Ultra-Fast CPU</option>
                      </select>
                    </div>
                  </div>

                  <!-- Kokoro Voices + Blender -->
                  <div id="fast-kokoro-area" class="tab-panel-inner">
                    <div class="row-between">
                      <div class="row" style="flex:1;">
                        <div class="field" style="flex:1;min-width:160px;">
                          <label for="kokoro-voice-search">Search 50+ Kokoro Voices</label>
                          <input type="search" id="kokoro-voice-search" placeholder="e.g. heart, michael, george, ja..." oninput="renderKokoroVoiceChips()" />
                        </div>
                        <div class="field" style="min-width:130px;">
                          <label for="kokoro-lang-filter">Language Bank</label>
                          <select id="kokoro-lang-filter" onchange="renderKokoroVoiceChips()">
                            <option value="all">All Languages</option>
                          </select>
                        </div>
                      </div>
                      <label class="row" for="kokoro-blend-toggle" style="cursor:pointer;margin-top:16px;">
                        <input type="checkbox" id="kokoro-blend-toggle" onchange="toggleBlendBuilder()" />
                        <span style="color:var(--gold-bright);">Weighted Voice Blender</span>
                      </label>
                    </div>

                    <div class="voice-chip-grid" id="kokoro-voice-grid"></div>

                    <div class="box hidden" id="kokoro-blend-box">
                      <div class="row-between" style="margin-bottom:8px;">
                        <span class="box-title" style="margin:0;">Interactive Weighted Voice Blender</span>
                        <div class="row">
                          <code id="blend-spec-preview">af_heart:0.6+am_michael:0.4</code>
                          <button type="button" class="btn-sm btn-cyan" onclick="auditionBlend()">Preview Blend</button>
                          <button type="button" class="btn-sm" onclick="addBlendRow()">+ Add Voice</button>
                        </div>
                      </div>
                      <div id="blend-rows" style="display:flex;flex-direction:column;gap:6px;"></div>
                    </div>
                  </div>

                  <!-- Magpie Voices -->
                  <div id="fast-magpie-area" class="tab-panel-inner hidden">
                    <span class="box-title" style="margin-bottom:2px;">NVIDIA Magpie 357M Speakers</span>
                    <div class="voice-chip-grid" id="magpie-voice-grid"></div>
                  </div>

                  <!-- OS Instant Voices -->
                  <div id="fast-instant-area" class="tab-panel-inner hidden">
                    <div class="field">
                      <label for="instant-voice-select">Installed OS Voice</label>
                      <select id="instant-voice-select"></select>
                    </div>
                  </div>
                </div>
              </div>

              <!-- Mode Panel 2: Studio Quality (Instruct) -->
              <div id="tabpanel-quality" role="tabpanel" aria-labelledby="tab-quality" hidden>
                <div class="card tab-panel-inner">
                  <div class="row-between">
                    <div class="field" style="min-width:240px;flex:1;">
                      <label for="quality-model-select">Qwen3-TTS CustomVoice Model</label>
                      <select id="quality-model-select">
                        <option value="1.7b">Qwen3-TTS 1.7B-CustomVoice (Flagship Studio)</option>
                        <option value="0.6b">Qwen3-TTS 0.6B-CustomVoice (Compact VRAM)</option>
                      </select>
                    </div>
                    <span id="quality-model-cache-badge" class="badge">Checking...</span>
                  </div>

                  <div class="field">
                    <span class="box-title" style="margin-bottom:2px;">CustomVoice Studio Speakers</span>
                    <div class="voice-chip-grid" id="qwen-speaker-grid"></div>
                  </div>

                  <div class="field">
                    <div class="row-between">
                      <label for="quality-instruct">Style / Emotion Instruction (<code>instruct</code>)</label>
                      <div class="row">
                        <button type="button" class="preset-pill" onclick="setInstruct('Speak warmly, calmly, and clearly like an attentive assistant.')">Warm Assistant</button>
                        <button type="button" class="preset-pill" onclick="setInstruct('Deliver with calm, authoritative documentary narration pacing.')">Documentary</button>
                        <button type="button" class="preset-pill" onclick="setInstruct('Speak energetically with bright enthusiasm and crisp articulation.')">Energetic</button>
                        <button type="button" class="preset-pill" onclick="setInstruct('Speak softly in a calm, reassuring low voice.')">Soft &amp; Calm</button>
                      </div>
                    </div>
                    <textarea id="quality-instruct" rows="2" placeholder="Optional: e.g. 'Speak warmly and slightly briskly with confident clarity'"></textarea>
                  </div>
                </div>
              </div>

              <!-- Mode Panel 3: Voice Design -->
              <div id="tabpanel-design" role="tabpanel" aria-labelledby="tab-design" hidden>
                <div class="card tab-panel-inner">
                  <div class="clone-banner">
                    <div>
                      <strong style="color:var(--gold-bright);">Qwen3-TTS 1.7B-VoiceDesign</strong>
                      <div class="muted">Synthesizes an original custom voice purely from your natural-language description.</div>
                    </div>
                    <span id="design-model-badge" class="badge">Checking...</span>
                  </div>

                  <div class="field">
                    <div class="row-between">
                      <label for="design-description">Voice Persona Description (<code>voice_description</code>)</label>
                      <div class="row">
                        <button type="button" class="preset-pill" onclick="setVoiceDesign('A warm, articulate baritone male narrator in his 40s with calm studio presence and crisp diction.')">Warm Baritone</button>
                        <button type="button" class="preset-pill" onclick="setVoiceDesign('A bright, friendly young female radio host with upbeat pacing and clear American pronunciation.')">Bright Host</button>
                        <button type="button" class="preset-pill" onclick="setVoiceDesign('A composed, thoughtful British female archivist with soft resonance and measured cadence.')">British Archivist</button>
                      </div>
                    </div>
                    <textarea id="design-description" rows="3" placeholder="Describe pitch, timbre, age, gender, accent, pacing, and emotional tone..."></textarea>
                  </div>

                  <div class="row">
                    <button type="button" class="btn-cyan" onclick="openProfileFromStudio('design')">Save Designed Voice as Profile</button>
                  </div>
                </div>
              </div>

              <!-- Mode Panel 4: Voice Cloning -->
              <div id="tabpanel-clone" role="tabpanel" aria-labelledby="tab-clone" hidden>
                <div class="card tab-panel-inner">
                  <div class="clone-banner">
                    <div>
                      <strong style="color:var(--gold-bright);">Zero-Shot Voice Cloning (Qwen3-TTS Base Models Only)</strong>
                      <div class="muted">Only <code>Qwen3-TTS 1.7B-Base</code> &amp; <code>0.6B-Base</code> support zero-shot cloning. Kokoro, Magpie, CustomVoice &amp; VoiceDesign do not clone.</div>
                    </div>
                    <div class="field" style="min-width:210px;">
                      <label for="clone-model-select">Cloning Model</label>
                      <select id="clone-model-select" onchange="updateCloneBannerStatus()">
                        <option value="1.7b">Qwen3-TTS 1.7B-Base (Best Fidelity)</option>
                        <option value="0.6b">Qwen3-TTS 0.6B-Base (Lower VRAM)</option>
                      </select>
                    </div>
                  </div>

                  <div class="row-between" id="clone-model-readiness-row">
                    <span id="clone-model-badge" class="badge">Checking Base Model...</span>
                    <button type="button" class="btn-sm btn-cyan hidden" id="btn-pull-clone-model" onclick="pullSelectedCloneModel()">Pull Base Model</button>
                  </div>

                  <!-- Reference Audio Dropzone + Mic + Saved Clips -->
                  <div class="dropzone" id="clone-dropzone">
                    <div style="font-weight:700;color:var(--gold-bright);">Drop a 3–15 second reference clip here (WAV, MP3, M4A, FLAC, OGG)</div>
                    <div class="muted" style="font-size:0.78rem;">Clean single-speaker speech without background music produces the sharpest clone.</div>
                    <div class="row">
                      <input type="file" id="clone-file-input" class="visually-hidden" accept=".wav,.mp3,.m4a,.flac,.ogg,.opus,.webm,audio/*" onchange="handleCloneFilePicked(this.files)" />
                      <button type="button" class="btn-gold" onclick="document.getElementById('clone-file-input').click()">Choose Audio File</button>
                      <button type="button" class="btn-cyan" id="btn-mic-record" onclick="toggleMicRecording()">Record Mic</button>
                      <select id="clone-saved-select" aria-label="Or choose saved reference clip" style="width:auto;min-width:210px;" onchange="selectSavedReferenceClip(this.value)">
                        <option value="">-- Or select saved clip --</option>
                      </select>
                    </div>
                  </div>

                  <!-- Active Reference Clip Waveform Preview -->
                  <div class="box hidden" id="clone-ref-preview-box">
                    <div class="row-between" style="margin-bottom:6px;">
                      <div class="row">
                        <strong id="clone-ref-filename" style="color:var(--gold-bright);">reference.wav</strong>
                        <span id="clone-ref-duration" class="badge badge-cyan">--s</span>
                      </div>
                      <div class="row">
                        <button type="button" class="btn-sm" onclick="toggleRefAudioPlay()" id="btn-ref-play">Play Clip</button>
                        <button type="button" class="btn-sm btn-danger" onclick="clearCloneReference()">Clear</button>
                      </div>
                    </div>
                    <div class="wave-box sm"><canvas id="clone-ref-canvas"></canvas></div>
                    <audio id="clone-ref-audio-el" class="hidden"></audio>
                  </div>

                  <!-- Optional Reference Transcript -->
                  <div class="field">
                    <div class="row-between">
                      <label for="clone-ref-text">Reference Transcript (<code>ref_text</code> — Optional)</label>
                      <div class="row">
                        <span id="tx-mcp-badge" class="badge">Transcription MCP: Checking...</span>
                        <button type="button" class="btn-sm btn-cyan" id="btn-transcribe-ref" onclick="transcribeReferenceClip()">Transcribe via Transcription MCP</button>
                      </div>
                    </div>
                    <p id="clone-ref-tip" class="muted" style="margin:2px 0 4px;font-size:0.76rem;">
                      Tip: Adding the exact spoken transcript (<code>ref_text</code>) engages full acoustic-text alignment and boosts clone fidelity; leaving it empty uses x-vector embedding mode.
                    </p>
                    <textarea id="clone-ref-text" rows="2" aria-describedby="clone-ref-tip" placeholder="Exact words spoken in your reference clip (or click Transcribe)..."></textarea>
                  </div>

                  <div class="row-between">
                    <button type="button" class="btn-cyan" onclick="openProfileFromStudio('clone')">Save as Reusable Cloned Voice Profile</button>
                    <span class="muted" style="font-size:0.76rem;">Stored safely in <code>~/.roshi-speech-mcp/voice_profiles.json</code></span>
                  </div>
                </div>
              </div>
            </div>

            <!-- Pinned Synthesis Controls & Actions Footer -->
            <footer class="studio-footer" aria-label="Synthesis controls and actions">
              <div class="studio-controls-grid">
                <div class="field">
                  <label for="studio-language">Language</label>
                  <select id="studio-language">
                    <option value="auto">Auto</option>
                  </select>
                </div>
                <div class="field">
                  <div class="row-between">
                    <label for="studio-speed">Speed</label>
                    <span id="studio-speed-val" class="mono" style="font-size:0.75rem;color:var(--gold-bright);">1.05x</span>
                  </div>
                  <input type="range" class="studio-range" id="studio-speed" min="0.50" max="2.00" step="0.05" value="1.05" oninput="syncSpeedSlider()" />
                </div>
                <div class="field">
                  <label for="studio-format">Output Format</label>
                  <select id="studio-format">
                    <option value="wav">WAV (Lossless PCM)</option>
                    <option value="mp3">MP3 (Compact 320k/VBR)</option>
                    <option value="flac">FLAC (Lossless Compressed)</option>
                    <option value="m4a">M4A (AAC)</option>
                    <option value="ogg">OGG (Vorbis)</option>
                  </select>
                </div>
                <div class="field">
                  <label for="studio-chime">Prepend Chime</label>
                  <div class="row" style="flex-wrap:nowrap;gap:4px;">
                    <select id="studio-chime" style="flex:1;">
                      <option value="">None</option>
                    </select>
                    <button type="button" class="btn-sm btn-cyan" onclick="previewSelectedChime()" title="Preview chime in browser">Play</button>
                  </div>
                </div>
                <div class="field">
                  <label for="studio-device">Host Speakers</label>
                  <select id="studio-device">
                    <option value="">Default System Output</option>
                  </select>
                </div>
                <div class="field">
                  <label for="studio-allow-fallback">Fallback Policy</label>
                  <label class="row" style="margin-top:4px;cursor:pointer;gap:5px;">
                    <input type="checkbox" id="studio-allow-fallback" />
                    <span style="font-size:0.75rem;">Allow fallback</span>
                  </label>
                </div>
              </div>

              <div class="studio-cta-row">
                <button type="button" class="btn-gold" onclick="runGenerateAudio(false)">Generate Audio File</button>
                <button type="button" class="btn-cyan" onclick="runGenerateAudio(true)">Generate &amp; Speak</button>
                <button type="button" class="btn-ok" onclick="runSpeakLive()">Speak Live on Speakers</button>
                <button type="button" onclick="runBrowserAudition()">Preview in Browser</button>
                <span class="muted" style="font-size:0.71rem;margin-left:auto;"><code>~/RoshiSpeech/generated/</code> &bull; Ctrl+Enter</span>
              </div>
            </footer>
          </main>

          <div class="pane-resizer" id="resizer-right" role="separator" aria-orientation="vertical" aria-label="Resize right panel" tabindex="0"></div>

          <!-- Right Rail: Generated Player, Waveform & History -->
          <aside class="right-rail" aria-label="Generated audio player and recent history">
            <div class="pane-head">
              <h2>Output &amp; History</h2>
              <button type="button" class="btn-sm" onclick="toggleRightPane()" aria-label="Collapse right panel">&raquo;</button>
            </div>
            <div class="pane-scroll">
              <div class="box" id="output-player-box">
                <div class="row-between" style="margin-bottom:6px;">
                  <span class="box-title" style="margin:0;">Audio Output Deck</span>
                  <span id="player-engine-badge" class="badge">Idle</span>
                </div>
                <div id="player-track-title" style="font-weight:700;font-size:0.84rem;word-break:break-word;">No track loaded yet</div>
                <div id="player-track-meta" class="muted" style="font-size:0.75rem;margin:3px 0 8px;">Generate speech or pick a recent take below.</div>
                <div class="wave-box"><canvas id="output-wave-canvas"></canvas></div>
                <div class="row-between" style="margin-top:8px;">
                  <div class="row">
                    <button type="button" class="btn-sm btn-gold" id="btn-out-play" onclick="toggleOutputPlay()" disabled>Play</button>
                    <button type="button" class="btn-sm" onclick="skipOutputAudio(-5)" disabled id="btn-out-back">-5s</button>
                    <button type="button" class="btn-sm" onclick="skipOutputAudio(5)" disabled id="btn-out-fwd">+5s</button>
                  </div>
                  <span id="player-time-readout" class="mono muted" style="font-size:0.75rem;">00:00 / 00:00</span>
                </div>
                <div class="row" style="margin-top:8px;">
                  <button type="button" class="btn-sm btn-cyan" id="btn-out-speakers" onclick="playLoadedOnSpeakers()" disabled>Play on Speakers</button>
                  <a class="btn-sm badge badge-gold hidden" id="btn-out-download" href="#" download>Download</a>
                </div>
                <audio id="output-audio-el" class="hidden"></audio>
              </div>

              <div class="field" style="flex:1;">
                <div class="row-between">
                  <span class="box-title" style="margin:0;">Recent Generations</span>
                  <button type="button" class="btn-sm" onclick="refreshGeneratedHistory()">Refresh</button>
                </div>
                <input type="search" id="history-filter" aria-label="Filter recent generations" placeholder="Search text, voice, engine..." oninput="renderHistoryList()" />
                <div id="history-list" style="display:flex;flex-direction:column;gap:7px;margin-top:4px;"></div>
              </div>
            </div>
          </aside>
        </div>
      </section>

      <!-- VIEW 2: Full Models, Engines & VRAM Manager -->
      <section class="view-panel" id="panel-models" aria-label="Models and VRAM Manager">
        <div class="page-scroll">
          <div class="page-wrap">
            <div class="card">
              <div class="card-head">
                <div>
                  <h2>GPU Hardware &amp; Model Manager Coordination</h2>
                  <div class="muted" style="font-size:0.82rem;">Coordinates warm VRAM loads &amp; idle reclamation with <a href="https://roshi.models.local/" target="_blank" rel="noopener">https://roshi.models.local/</a></div>
                </div>
                <div class="row">
                  <button type="button" class="btn-cyan" onclick="unloadQwenVram()">Unload Qwen3 VRAM</button>
                  <button type="button" class="btn-gold" onclick="openVramModal()">Coordinate / Reclaim VRAM</button>
                </div>
              </div>
              <div id="models-gpu-overview" class="grid-3"></div>
            </div>

            <div class="card">
              <div class="card-head">
                <h2>Kokoro-82M ONNX (Fast Local Neural TTS)</h2>
                <div class="row">
                  <button type="button" class="btn-sm btn-cyan" onclick="warmLoadModel('kokoro', 'auto')">Warm Load Best</button>
                  <button type="button" class="btn-sm" onclick="unloadModel('kokoro')">Unload RAM</button>
                </div>
              </div>
              <div id="models-kokoro-grid" class="grid-3"></div>
            </div>

            <div class="card">
              <div class="card-head">
                <h2>NVIDIA Magpie 357M (NeMo-Speech.cpp Native CUDA C++)</h2>
                <button type="button" class="btn-sm btn-gold" onclick="pullModel('magpie', 'magpie')">Pull / Verify Magpie</button>
              </div>
              <div id="models-magpie-grid" class="grid-2"></div>
            </div>

            <div class="card">
              <div class="card-head">
                <h2>Qwen3-TTS GPU Models (Expressive, Voice Design &amp; Cloning)</h2>
                <span id="models-qwen-runtime-badge" class="badge">Checking...</span>
              </div>
              <div id="models-qwen-grid" class="grid-2"></div>
            </div>

            <div class="card">
              <div class="card-head">
                <h2>OS Instant Safety Fallback</h2>
                <span id="models-instant-badge" class="badge">Checking...</span>
              </div>
              <div id="models-instant-info" class="muted" style="font-size:0.84rem;"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- VIEW 3: Full Voices & Profiles Browser -->
      <section class="view-panel" id="panel-voices" aria-label="Voices and Profiles Browser">
        <div class="page-scroll">
          <div class="page-wrap">
            <div class="card">
              <div class="card-head">
                <div>
                  <h2>Saved Named Voice Profiles (Cloned, Designed &amp; Tuned)</h2>
                  <div class="muted" style="font-size:0.82rem;">Click Audition to preview right in your browser, or Load into Studio to edit and synthesize.</div>
                </div>
                <button type="button" class="btn-gold" onclick="openProfileModal()">+ Save New Profile</button>
              </div>
              <div id="voices-profiles-grid" class="grid-3"></div>
            </div>

            <div class="card">
              <div class="card-head">
                <h2>Built-in Engine Voices Directory</h2>
                <div class="row">
                  <input type="search" id="voices-dir-search" aria-label="Filter built-in voices" placeholder="Search voice name or language..." style="width:230px;" oninput="renderVoicesBrowser()" />
                </div>
              </div>
              <div id="voices-directory-body" class="tab-panel-inner"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- VIEW 4: Hosting, LAN Share, OpenAI API & Settings -->
      <section class="view-panel" id="panel-hosting" aria-label="Hosting and Settings">
        <div class="page-scroll">
          <div class="page-wrap">
            <section class="card" id="hosting-card">
              <div class="card-head">
                <div class="row">
                  <h2>Hosting &amp; Intranet (LAN) Access</h2>
                  <span id="hosting-mode-badge" class="badge badge-ok">LOCAL ONLY</span>
                  <span id="hosting-auth-badge" class="badge">Local Loopback Only</span>
                  <span id="hosting-sm-badge" class="badge">Server Manager: Standalone</span>
                </div>
                <div class="row">
                  <button type="button" id="btn-hosting-toggle" class="btn-gold" onclick="toggleHostingMode()">Enable Intranet (LAN)</button>
                  <button type="button" onclick="rotateHostingToken()">Rotate Token</button>
                  <button type="button" onclick="revealHostingToken()">Reveal Token</button>
                </div>
              </div>
              <div id="hosting-summary" class="muted" style="font-size:0.84rem;">Loading hosting status...</div>
              <div class="grid-3" style="margin-top:12px;">
                <div class="box">
                  <span class="box-title">Canonical &amp; LAN URLs</span>
                  <div id="hosting-urls" class="mono" style="display:flex;flex-direction:column;gap:4px;font-size:0.78rem;">
                    <a href="https://roshi.speech.local/">https://roshi.speech.local/</a>
                  </div>
                </div>
                <div class="box">
                  <span class="box-title">Authentication &amp; Token</span>
                  <div id="hosting-token-info" class="muted">Not configured yet</div>
                  <div id="hosting-token-revealed" class="hidden" style="margin-top:8px;"></div>
                </div>
                <div class="box">
                  <span class="box-title">Multi-Device Connect</span>
                  <pre id="hosting-connect-cmd"></pre>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <h2>Global Speech Defaults &amp; OpenAI TTS API</h2>
                <button type="button" class="btn-cyan" onclick="testChime()">Test Host Ping Chime</button>
              </div>
              <div class="grid-3">
                <div class="box">
                  <span class="box-title">Active Voice Defaults</span>
                  <div id="voice-defaults" class="muted">Loading...</div>
                </div>
                <div class="box">
                  <span class="box-title">Warm Engines &amp; Playback Queue</span>
                  <div id="voice-engines" class="muted">Loading...</div>
                </div>
                <div class="box">
                  <span class="box-title">OpenAI-Compatible TTS Endpoint</span>
                  <pre id="openai-tts-cmd"></pre>
                </div>
              </div>
              <div class="row" style="margin-top:12px;padding-top:12px;border-top:1px solid var(--line);">
                <button type="button" id="btn-mute-toggle" onclick="toggleHostMute()">Toggle Host Mute</button>
                <button type="button" onclick="saveCurrentDefaults()">Set Current Studio Voice as Default</button>
              </div>
            </section>
          </div>
        </div>
      </section>
    </div>
  </div>

  <!-- Zen Mokugyo & Mallet Loader Overlay -->
  <div class="mokugyo-overlay" id="mokugyo-overlay" aria-live="polite">
    <div class="mokugyo-card">
      <div class="mokugyo-stage">
        <svg class="mokugyo-svg" viewBox="0 0 132 106" fill="none" aria-hidden="true">
          <circle class="mokugyo-ripple" cx="44" cy="36" r="18" stroke="#d4a853" stroke-width="1.8" />
          <circle class="mokugyo-ripple-2" cx="44" cy="36" r="18" stroke="#38bdf8" stroke-width="1.3" />
        </svg>
        <img class="mokugyo-img" src="/assets/mokugyo.png" alt="Carved wooden Zen mokugyo" />
        <img class="mokugyo-mallet-img" src="/assets/mokugyo-mallet.png" alt="Zen mokugyo mallet" />
      </div>
      <div class="loader-caption" id="mokugyo-caption">Synthesizing speech locally...</div>
      <div class="loader-sub" id="mokugyo-sub">Preparing neural waveform</div>
    </div>
  </div>

  <!-- Save / Edit Voice Profile Native Dialog -->
  <dialog id="dlg-profile" class="studio-dialog" aria-labelledby="dlg-profile-title">
    <div class="dlg-head">
      <h1 id="dlg-profile-title">Save Named Voice Profile</h1>
      <button type="button" class="btn-sm" onclick="document.getElementById('dlg-profile').close()">Close</button>
    </div>
    <form id="profile-form" onsubmit="submitProfileForm(event)" style="display:flex;flex-direction:column;gap:10px;">
      <div class="grid-2">
        <div class="field">
          <label for="pf-name">Profile Name</label>
          <input type="text" id="pf-name" required placeholder="e.g. studio-narrator or my-clone" />
        </div>
        <div class="field">
          <label for="pf-profile">Mode / Tier</label>
          <select id="pf-profile" onchange="syncProfileModalMode()">
            <option value="fast">fast (Kokoro-82M)</option>
            <option value="magpie">magpie (NVIDIA Magpie)</option>
            <option value="quality">quality (Qwen3 CustomVoice)</option>
            <option value="design">design (Qwen3 VoiceDesign)</option>
            <option value="clone">clone (Qwen3 Voice Clone)</option>
            <option value="instant">instant (OS Speech)</option>
          </select>
        </div>
      </div>
      <div class="grid-2">
        <div class="field">
          <label for="pf-voice">Voice / Blend / Speaker</label>
          <input type="text" id="pf-voice" value="af_heart" />
        </div>
        <div class="field">
          <label for="pf-language">Language</label>
          <input type="text" id="pf-language" value="en-us" />
        </div>
      </div>
      <div class="grid-2">
        <div class="field">
          <label for="pf-speed">Speed</label>
          <input type="number" id="pf-speed" min="0.5" max="2.0" step="0.05" value="1.0" />
        </div>
        <div class="field">
          <label for="pf-chime">Default Chime</label>
          <input type="text" id="pf-chime" placeholder="optional: ping, attention, none" />
        </div>
      </div>
      <div class="field" id="pf-instruct-wrap">
        <label for="pf-instruct">Style Instruction (<code>instruct</code>)</label>
        <input type="text" id="pf-instruct" placeholder="e.g. Speak warmly and calmly" />
      </div>
      <div class="field hidden" id="pf-design-wrap">
        <label for="pf-design-desc">Voice Design Description</label>
        <textarea id="pf-design-desc" rows="2"></textarea>
      </div>
      <div class="field hidden" id="pf-clone-wrap">
        <label for="pf-ref-audio">Reference Audio Clip (<code>ref_audio</code>)</label>
        <input type="text" id="pf-ref-audio" />
        <label for="pf-ref-text" style="margin-top:4px;">Reference Transcript (<code>ref_text</code>)</label>
        <textarea id="pf-ref-text" rows="2"></textarea>
      </div>
      <div class="field">
        <label for="pf-notes">Notes</label>
        <input type="text" id="pf-notes" placeholder="Optional description" />
      </div>
      <div class="row" style="justify-content:flex-end;margin-top:6px;">
        <button type="button" onclick="document.getElementById('dlg-profile').close()">Cancel</button>
        <button type="submit" class="btn-gold">Save Voice Profile</button>
      </div>
    </form>
  </dialog>

  <!-- Model Manager VRAM Coordination Dialog -->
  <dialog id="dlg-vram" class="studio-dialog" aria-labelledby="dlg-vram-title">
    <div class="dlg-head">
      <h1 id="dlg-vram-title">GPU VRAM Coordination (Model Manager)</h1>
      <button type="button" class="btn-sm" onclick="document.getElementById('dlg-vram').close()">Close</button>
    </div>
    <div id="dlg-vram-body" style="font-size:0.83rem;display:flex;flex-direction:column;gap:10px;">
      Checking VRAM allocations...
    </div>
  </dialog>

  <!-- Confirm Delete Dialog -->
  <dialog id="dlg-confirm" class="studio-dialog" aria-labelledby="dlg-confirm-title">
    <div class="dlg-head">
      <h1 id="dlg-confirm-title">Confirm Action</h1>
      <button type="button" class="btn-sm" onclick="document.getElementById('dlg-confirm').close()">Close</button>
    </div>
    <p id="dlg-confirm-msg" style="margin:0 0 14px;font-size:0.86rem;"></p>
    <div class="row" style="justify-content:flex-end;">
      <button type="button" autofocus onclick="document.getElementById('dlg-confirm').close()">Cancel</button>
      <button type="button" class="btn-danger" id="dlg-confirm-ok">Delete</button>
    </div>
  </dialog>

  <div class="toast hidden" id="toast" role="status" aria-live="polite"></div>
"""

_STUDIO_JS = r"""
  const LAYOUT_KEYS = {
    leftCol: 'roshiSpeechLeftCollapsed',
    rightCol: 'roshiSpeechRightCollapsed',
    leftW: 'roshiSpeechLeftW',
    rightW: 'roshiSpeechRightW',
    view: 'roshiSpeechWorkspace'
  };

  let STATE = {
    studio: null,
    status: null,
    hosting: null,
    generated: [],
    referenceClips: [],
    mode: 'fast',
    fastEngine: 'kokoro',
    selectedKokoroVoice: 'af_heart',
    selectedMagpieVoice: 'Aria',
    selectedQwenSpeaker: 'Ryan',
    blendEnabled: false,
    blendVoices: [
      { voice: 'af_heart', weight: 0.6 },
      { voice: 'am_michael', weight: 0.4 }
    ],
    cloneRefAudio: '',
    cloneRefUrl: '',
    cloneRefFilename: '',
    cloneRefDuration: null,
    outputTrack: null,
    outputPeaks: [],
    refPeaks: [],
    pullJobs: {}
  };

  let leftCollapsed = (() => { try { return localStorage.getItem(LAYOUT_KEYS.leftCol) === '1'; } catch { return false; } })();
  let rightCollapsed = (() => { try { return localStorage.getItem(LAYOUT_KEYS.rightCol) === '1'; } catch { return false; } })();
  let viewMode = 'normal';
  let preTheater = null;
  let audioCtxShared = null;
  let micRec = null;

  function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }

  function showToast(msg, isErr = false) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.className = 'toast' + (isErr ? ' err' : '');
    clearTimeout(el._tid);
    el._tid = setTimeout(() => el.classList.add('hidden'), 4200);
  }

  function showMokugyo(caption, sub = 'Please wait...') {
    const ov = document.getElementById('mokugyo-overlay');
    const c = document.getElementById('mokugyo-caption');
    const s = document.getElementById('mokugyo-sub');
    if (c) c.textContent = caption || 'Working...';
    if (s) s.textContent = sub || '';
    if (ov) ov.classList.add('open');
  }
  function hideMokugyo() {
    const ov = document.getElementById('mokugyo-overlay');
    if (ov) ov.classList.remove('open');
  }

  function bearerHeaders() {
    const tok = sessionStorage.getItem('roshiSpeechBearer') || localStorage.getItem('roshiSpeechBearer') || '';
    return tok ? { 'Authorization': 'Bearer ' + tok } : {};
  }

  async function api(path, method = 'GET', body = null) {
    const opts = { method, headers: { ...bearerHeaders() } };
    if (body !== null) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    if (res.status === 401) {
      const entered = window.prompt('Intranet Bearer token required for LAN access:');
      if (entered) {
        sessionStorage.setItem('roshiSpeechBearer', entered.trim());
        return api(path, method, body);
      }
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || data.agent_guidance || ('HTTP ' + res.status));
      err.payload = data;
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function fmtSec(sec) {
    const n = Math.max(0, Number(sec) || 0);
    const m = Math.floor(n / 60);
    const s = Math.floor(n % 60);
    return String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
  }

  function fmtBytes(bytes) {
    const b = Number(bytes) || 0;
    if (b < 1024) return b + ' B';
    if (b < 1048576) return (b / 1024).toFixed(1) + ' KB';
    return (b / 1048576).toFixed(2) + ' MB';
  }

  /* ── Layout, Splitters, Theater & Fullscreen ──────────────────────── */
  function syncLayoutUI() {
    const grid = document.getElementById('studio-grid');
    if (grid) {
      grid.setAttribute('data-left-collapsed', leftCollapsed ? 'true' : 'false');
      grid.setAttribute('data-right-collapsed', rightCollapsed ? 'true' : 'false');
    }
    if (viewMode === 'normal') document.body.removeAttribute('data-view-mode');
    else document.body.setAttribute('data-view-mode', viewMode);

    const bL = document.getElementById('btn-layout-left');
    const bR = document.getElementById('btn-layout-right');
    const bT = document.getElementById('btn-layout-theater');
    const bF = document.getElementById('btn-layout-fullscreen');
    if (bL) bL.setAttribute('aria-pressed', (!leftCollapsed && viewMode === 'normal') ? 'true' : 'false');
    if (bR) bR.setAttribute('aria-pressed', (!rightCollapsed && viewMode === 'normal') ? 'true' : 'false');
    if (bT) bT.setAttribute('aria-pressed', viewMode === 'theater' ? 'true' : 'false');
    if (bF) bF.setAttribute('aria-pressed', viewMode === 'immersive' ? 'true' : 'false');
    requestAnimationFrame(() => {
      drawWaveCanvas('output-wave-canvas', STATE.outputPeaks, getOutputProgress());
      drawWaveCanvas('clone-ref-canvas', STATE.refPeaks, getRefProgress());
    });
  }

  function exitSpecialMode() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    viewMode = 'normal';
    if (preTheater) {
      leftCollapsed = preTheater.left;
      rightCollapsed = preTheater.right;
      preTheater = null;
    }
    syncLayoutUI();
  }

  function toggleLeftPane() {
    if (viewMode !== 'normal') { exitSpecialMode(); leftCollapsed = false; }
    else leftCollapsed = !leftCollapsed;
    try { localStorage.setItem(LAYOUT_KEYS.leftCol, leftCollapsed ? '1' : '0'); } catch {}
    syncLayoutUI();
  }

  function toggleRightPane() {
    if (viewMode !== 'normal') { exitSpecialMode(); rightCollapsed = false; }
    else rightCollapsed = !rightCollapsed;
    try { localStorage.setItem(LAYOUT_KEYS.rightCol, rightCollapsed ? '1' : '0'); } catch {}
    syncLayoutUI();
  }

  function toggleTheaterMode() {
    if (viewMode === 'theater') { exitSpecialMode(); return; }
    if (!preTheater) preTheater = { left: leftCollapsed, right: rightCollapsed };
    viewMode = 'theater';
    syncLayoutUI();
  }

  function toggleFullscreenMode() {
    if (viewMode === 'immersive') { exitSpecialMode(); return; }
    if (!preTheater) preTheater = { left: leftCollapsed, right: rightCollapsed };
    viewMode = 'immersive';
    syncLayoutUI();
    document.documentElement.requestFullscreen?.().catch(() => {});
  }

  document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement && viewMode === 'immersive') {
      exitSpecialMode();
    }
  });

  function initResizers() {
    try {
      const lw = localStorage.getItem(LAYOUT_KEYS.leftW);
      const rw = localStorage.getItem(LAYOUT_KEYS.rightW);
      if (lw) document.documentElement.style.setProperty('--left-pane-w', lw + 'px');
      if (rw) document.documentElement.style.setProperty('--right-pane-w', rw + 'px');
    } catch {}

    function attach(id, cssVar, lsKey, defaultW, minW, maxW, isLeft) {
      const handle = document.getElementById(id);
      if (!handle) return;
      let startX = 0, startW = defaultW;
      const getCur = () => parseInt(getComputedStyle(document.documentElement).getPropertyValue(cssVar), 10) || defaultW;
      const apply = (w) => {
        const clamped = Math.max(minW, Math.min(maxW, Math.round(w)));
        document.documentElement.style.setProperty(cssVar, clamped + 'px');
        try { localStorage.setItem(lsKey, String(clamped)); } catch {}
      };
      handle.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        startX = e.clientX;
        startW = getCur();
        handle.classList.add('dragging');
        document.body.classList.add('is-resizing');
        handle.setPointerCapture(e.pointerId);
      });
      handle.addEventListener('pointermove', (e) => {
        if (!handle.classList.contains('dragging')) return;
        const delta = e.clientX - startX;
        apply(isLeft ? startW + delta : startW - delta);
      });
      const finish = () => {
        if (!handle.classList.contains('dragging')) return;
        handle.classList.remove('dragging');
        document.body.classList.remove('is-resizing');
        requestAnimationFrame(() => drawWaveCanvas('output-wave-canvas', STATE.outputPeaks, getOutputProgress()));
      };
      handle.addEventListener('pointerup', finish);
      handle.addEventListener('pointercancel', finish);
      handle.addEventListener('dblclick', () => apply(defaultW));
      handle.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowLeft') { e.preventDefault(); apply(getCur() + (isLeft ? -16 : 16)); }
        if (e.key === 'ArrowRight') { e.preventDefault(); apply(getCur() + (isLeft ? 16 : -16)); }
      });
    }
    attach('resizer-left', '--left-pane-w', LAYOUT_KEYS.leftW, 312, 230, 440, true);
    attach('resizer-right', '--right-pane-w', LAYOUT_KEYS.rightW, 344, 250, 480, false);
  }

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      const studioOpen = document.getElementById('panel-studio')?.classList.contains('active');
      if (studioOpen && !document.querySelector('dialog[open]')) {
        e.preventDefault();
        runGenerateAudio(false);
      }
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target && e.target.closest && e.target.closest('input, textarea, select, [contenteditable]')) return;
    if (document.querySelector('dialog[open]')) return;
    if (e.key === 't' || e.key === 'T') { e.preventDefault(); toggleTheaterMode(); }
    else if (e.key === 'f' || e.key === 'F') { e.preventDefault(); toggleFullscreenMode(); }
  });

  function switchWorkspace(name) {
    document.querySelectorAll('.rail-btn').forEach(b => b.classList.toggle('active', b.dataset.view === name));
    document.querySelectorAll('.view-panel').forEach(p => p.classList.toggle('active', p.id === 'panel-' + name));
    try { localStorage.setItem(LAYOUT_KEYS.view, name); } catch {}
    if (name === 'studio') {
      requestAnimationFrame(() => {
        drawWaveCanvas('output-wave-canvas', STATE.outputPeaks, getOutputProgress());
        drawWaveCanvas('clone-ref-canvas', STATE.refPeaks, getRefProgress());
      });
    }
  }

  /* ── Mode Tabs & Text Stats ───────────────────────────────────────── */
  function selectModeTab(mode) {
    STATE.mode = mode;
    const tabs = Array.from(document.querySelectorAll('#studio-mode-tablist [role="tab"]'));
    tabs.forEach(t => {
      const active = t.dataset.mode === mode;
      t.setAttribute('aria-selected', active ? 'true' : 'false');
      t.toggleAttribute('focusgroupstart', active);
      const panel = document.getElementById('tabpanel-' + t.dataset.mode);
      if (panel) panel.hidden = !active;
    });
    populateLanguageSelect();
    updateCloneBannerStatus();
  }

  (function initModeTabs() {
    const bar = document.getElementById('studio-mode-tablist');
    if (!bar) return;
    const tabs = Array.from(bar.querySelectorAll('[role="tab"]'));
    tabs.forEach((tab, idx) => {
      tab.addEventListener('click', () => selectModeTab(tab.dataset.mode));
      tab.addEventListener('keydown', (e) => {
        let next = -1;
        if (e.key === 'ArrowRight') next = (idx + 1) % tabs.length;
        if (e.key === 'ArrowLeft') next = (idx - 1 + tabs.length) % tabs.length;
        if (next >= 0) {
          e.preventDefault();
          tabs[next].focus();
          selectModeTab(tabs[next].dataset.mode);
        }
      });
    });
  })();

  function cleanTextPreview(raw) {
    return String(raw || '')
      .replace(/```[\s\S]*?```/g, ' ')
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .replace(/https?:\/\/\S+/g, '')
      .replace(/`([^`]+)`/g, '$1')
      .replace(/(\*\*|__|\*|_)/g, '')
      .replace(/\s+/g, ' ').trim();
  }

  function updateTextStats() {
    const raw = document.getElementById('studio-text')?.value || '';
    const clean = document.getElementById('studio-clean-md')?.checked;
    const txt = clean ? cleanTextPreview(raw) : raw.trim();
    const words = txt ? txt.split(/\s+/).length : 0;
    const speed = parseFloat(document.getElementById('studio-speed')?.value || '1.0') || 1.0;
    const estSec = txt.length ? Math.max(0.4, (txt.length / 14.5) / speed) : 0;
    const el = document.getElementById('studio-text-stats');
    if (el) el.textContent = `${txt.length} chars · ${words} words · ~${estSec.toFixed(1)}s est.`;
  }

  function syncSpeedSlider() {
    const sl = document.getElementById('studio-speed');
    if (!sl) return;
    const min = parseFloat(sl.min || '0.5'), max = parseFloat(sl.max || '2.0'), val = parseFloat(sl.value || '1.0');
    const pct = ((val - min) / (max - min)) * 100;
    sl.style.setProperty('--slider-progress', pct.toFixed(1) + '%');
    const lbl = document.getElementById('studio-speed-val');
    if (lbl) lbl.textContent = val.toFixed(2) + 'x';
    updateTextStats();
  }

  function fillSampleText(kind) {
    const samples = {
      briefing: "## System Status Briefing\nAll local speech engines are online. Kokoro-82M responds in under 150 milliseconds, and Qwen3-TTS is ready on GPU for expressive narration.",
      story: "In the quiet courtyard before dawn, only the faint rhythm of the wooden mokugyo marked the passing seconds, steady and unhurried.",
      clone: "This is a local zero-shot voice cloning test running completely offline on Roshi's Speech Studio."
    };
    const el = document.getElementById('studio-text');
    if (el) { el.value = samples[kind] || samples.briefing; updateTextStats(); }
  }

  /* ── Fast Engine, Kokoro Blender & Mode Controls ──────────────────── */
  function selectFastEngine(eng) {
    STATE.fastEngine = eng;
    document.querySelectorAll('#fast-engine-pills [data-fast-engine]').forEach(b => {
      b.classList.toggle('is-active', b.dataset.fastEngine === eng);
    });
    document.getElementById('fast-kokoro-area')?.classList.toggle('hidden', eng !== 'kokoro');
    document.getElementById('kokoro-variant-wrap')?.classList.toggle('hidden', eng !== 'kokoro');
    document.getElementById('fast-magpie-area')?.classList.toggle('hidden', eng !== 'magpie');
    document.getElementById('fast-instant-area')?.classList.toggle('hidden', eng !== 'instant');
    populateLanguageSelect();
  }

  function allKokoroVoicesFlat() {
    const map = STATE.studio?.voices?.kokoro?.voices_by_language || {};
    const out = [];
    for (const [lang, list] of Object.entries(map)) {
      for (const v of list) out.push({ voice: v, lang });
    }
    return out;
  }

  function toggleBlendBuilder() {
    STATE.blendEnabled = Boolean(document.getElementById('kokoro-blend-toggle')?.checked);
    document.getElementById('kokoro-blend-box')?.classList.toggle('hidden', !STATE.blendEnabled);
    renderBlendRows();
  }

  function computeBlendSpec() {
    const active = STATE.blendVoices.filter(x => x.voice && Number(x.weight) > 0);
    if (!active.length) return STATE.selectedKokoroVoice || 'af_heart';
    return active.map(x => `${x.voice}:${Number(x.weight).toFixed(2).replace(/0+$/, '').replace(/\.$/, '')}`).join('+');
  }

  function renderBlendRows() {
    const box = document.getElementById('blend-rows');
    const prev = document.getElementById('blend-spec-preview');
    if (!box) return;
    const all = allKokoroVoicesFlat();
    box.innerHTML = STATE.blendVoices.map((row, idx) => {
      const opts = all.map(x => `<option value="${esc(x.voice)}" ${x.voice === row.voice ? 'selected' : ''}>${esc(x.voice)} (${esc(x.lang)})</option>`).join('');
      return `
        <div class="row" style="flex-wrap:nowrap;">
          <select aria-label="Blend voice ${idx + 1}" style="flex:1;" onchange="STATE.blendVoices[${idx}].voice=this.value;renderBlendPreview()">${opts}</select>
          <input type="range" class="studio-range" aria-label="Blend weight ${idx + 1}" min="0.1" max="1.0" step="0.05" value="${row.weight}" style="width:120px;--slider-progress:${row.weight * 100}%" oninput="STATE.blendVoices[${idx}].weight=parseFloat(this.value);this.nextElementSibling.textContent=Number(this.value).toFixed(2);this.style.setProperty('--slider-progress',(this.value*100)+'%');renderBlendPreview()" />
          <span class="mono" style="width:38px;font-size:0.75rem;">${Number(row.weight).toFixed(2)}</span>
          ${STATE.blendVoices.length > 1 ? `<button type="button" class="btn-sm btn-danger" onclick="STATE.blendVoices.splice(${idx},1);renderBlendRows()">&times;</button>` : ''}
        </div>
      `;
    }).join('');
    renderBlendPreview();
  }

  function renderBlendPreview() {
    const prev = document.getElementById('blend-spec-preview');
    if (prev) prev.textContent = computeBlendSpec();
  }

  function addBlendRow() {
    const all = allKokoroVoicesFlat();
    const pick = all.find(x => !STATE.blendVoices.some(b => b.voice === x.voice))?.voice || 'af_nova';
    STATE.blendVoices.push({ voice: pick, weight: 0.5 });
    renderBlendRows();
  }

  function addVoiceToBlend(voice) {
    selectModeTab('fast');
    selectFastEngine('kokoro');
    const chk = document.getElementById('kokoro-blend-toggle');
    if (chk && !chk.checked) { chk.checked = true; STATE.blendEnabled = true; document.getElementById('kokoro-blend-box')?.classList.remove('hidden'); }
    if (!STATE.blendVoices.some(x => x.voice === voice)) {
      STATE.blendVoices.push({ voice, weight: 0.5 });
    }
    renderBlendRows();
    switchWorkspace('studio');
    showToast(`Added ${voice} to Kokoro blend.`);
  }

  function renderKokoroVoiceChips() {
    const grid = document.getElementById('kokoro-voice-grid');
    if (!grid) return;
    const q = (document.getElementById('kokoro-voice-search')?.value || '').trim().toLowerCase();
    const langF = document.getElementById('kokoro-lang-filter')?.value || 'all';
    const items = allKokoroVoicesFlat().filter(it => {
      if (langF !== 'all' && it.lang !== langF) return false;
      if (q && !it.voice.toLowerCase().includes(q) && !it.lang.toLowerCase().includes(q)) return false;
      return true;
    });
    grid.innerHTML = items.map(it => {
      const sel = STATE.selectedKokoroVoice === it.voice;
      const gender = (it.voice[1] === 'f') ? 'F' : (it.voice[1] === 'm' ? 'M' : '?');
      return `
        <div class="voice-chip ${sel ? 'selected' : ''}" onclick="STATE.selectedKokoroVoice='${esc(it.voice)}';renderKokoroVoiceChips();">
          <div>
            <div style="font-weight:700;">${esc(it.voice)}</div>
            <div class="muted" style="font-size:0.70rem;">${esc(it.lang)} &bull; ${gender}</div>
          </div>
          <button type="button" class="btn-sm btn-cyan" onclick="event.stopPropagation();auditionVoice('fast','${esc(it.voice)}','${esc(it.lang)}')" title="Preview ${esc(it.voice)}">&#9654;</button>
        </div>
      `;
    }).join('') || '<div class="muted">No Kokoro voices match your filter.</div>';
  }

  function renderMagpieVoices() {
    const grid = document.getElementById('magpie-voice-grid');
    if (!grid) return;
    const list = STATE.studio?.voices?.magpie?.speakers || [];
    grid.innerHTML = list.map(sp => {
      const sel = STATE.selectedMagpieVoice === sp.name;
      return `
        <div class="voice-chip ${sel ? 'selected' : ''}" onclick="STATE.selectedMagpieVoice='${esc(sp.name)}';renderMagpieVoices();">
          <div>
            <div style="font-weight:700;">${esc(sp.name)}</div>
            <div class="muted" style="font-size:0.70rem;">${esc(sp.style)}</div>
          </div>
          <button type="button" class="btn-sm btn-cyan" onclick="event.stopPropagation();auditionVoice('magpie','${esc(sp.name)}','en-US')" title="Preview ${esc(sp.name)}">&#9654;</button>
        </div>
      `;
    }).join('');
  }

  function renderQwenSpeakers() {
    const grid = document.getElementById('qwen-speaker-grid');
    if (!grid) return;
    const list = STATE.studio?.voices?.qwen3?.custom_speakers || [];
    grid.innerHTML = list.map(sp => {
      const sel = STATE.selectedQwenSpeaker === sp.name;
      return `
        <div class="voice-chip ${sel ? 'selected' : ''}" onclick="STATE.selectedQwenSpeaker='${esc(sp.name)}';renderQwenSpeakers();">
          <div>
            <div style="font-weight:700;">${esc(sp.name)} <span class="muted">(${esc(sp.language)})</span></div>
            <div class="muted" style="font-size:0.70rem;">${esc(sp.style)}</div>
          </div>
          <button type="button" class="btn-sm btn-cyan" onclick="event.stopPropagation();auditionVoice('quality','${esc(sp.name)}','English')" title="Preview ${esc(sp.name)}">&#9654;</button>
        </div>
      `;
    }).join('');
  }

  function setInstruct(txt) {
    const el = document.getElementById('quality-instruct');
    if (el) el.value = txt;
  }

  function setVoiceDesign(txt) {
    const el = document.getElementById('design-description');
    if (el) el.value = txt;
  }

  function populateLanguageSelect() {
    const sel = document.getElementById('studio-language');
    if (!sel || !STATE.studio) return;
    const prev = sel.value;
    let langs = ['auto'];
    if (STATE.mode === 'fast') {
      if (STATE.fastEngine === 'kokoro') langs = ['auto', ...(STATE.studio.languages?.kokoro || ['en-us'])];
      else if (STATE.fastEngine === 'magpie') langs = STATE.studio.languages?.magpie || ['en-US'];
      else langs = ['en-us'];
    } else {
      langs = STATE.studio.languages?.qwen3 || ['English', 'Auto'];
    }
    sel.innerHTML = langs.map(l => `<option value="${esc(l)}">${esc(l)}</option>`).join('');
    if (langs.includes(prev)) sel.value = prev;
  }

  /* ── Cloning Panel: Dropzone, Mic, Waveform & Transcription MCP ───── */
  function updateCloneBannerStatus() {
    const qwen = STATE.studio?.engines?.quality || {};
    const details = qwen.model_details || {};
    const sz = document.getElementById('clone-model-select')?.value || '1.7b';
    const alias = sz + '-base';
    const cached = Boolean(details[alias]?.cached);
    const warm = STATE.studio?.qwen_warm_state?.loaded_alias === alias;
    const badge = document.getElementById('clone-model-badge');
    const pullBtn = document.getElementById('btn-pull-clone-model');
    if (badge) {
      badge.className = 'badge ' + (warm ? 'badge-ok' : (cached ? 'badge-cyan' : 'badge-warn'));
      badge.textContent = warm ? `${alias} Warm in VRAM` : (cached ? `${alias} Cached & Ready` : `${alias} Not Downloaded`);
    }
    if (pullBtn) pullBtn.classList.toggle('hidden', cached);

    const qSelSz = document.getElementById('quality-model-select')?.value || '1.7b';
    const qAlias = qSelSz + '-custom';
    const qBadge = document.getElementById('quality-model-cache-badge');
    if (qBadge) {
      const qc = Boolean(details[qAlias]?.cached);
      const qw = STATE.studio?.qwen_warm_state?.loaded_alias === qAlias;
      qBadge.className = 'badge ' + (qw ? 'badge-ok' : (qc ? 'badge-cyan' : 'badge-warn'));
      qBadge.textContent = qw ? `${qAlias} Warm in VRAM` : (qc ? `${qAlias} Cached` : `${qAlias} Not Downloaded`);
    }
    const dBadge = document.getElementById('design-model-badge');
    if (dBadge) {
      const dc = Boolean(details['1.7b-design']?.cached);
      const dw = STATE.studio?.qwen_warm_state?.loaded_alias === '1.7b-design';
      dBadge.className = 'badge ' + (dw ? 'badge-ok' : (dc ? 'badge-cyan' : 'badge-warn'));
      dBadge.textContent = dw ? '1.7b-design Warm in VRAM' : (dc ? '1.7b-design Cached' : '1.7b-design Not Downloaded (Pull in Models)');
    }

    const tx = STATE.studio?.transcription_mcp || {};
    const txBadge = document.getElementById('tx-mcp-badge');
    const txBtn = document.getElementById('btn-transcribe-ref');
    if (txBadge) {
      txBadge.className = 'badge ' + (tx.ready ? 'badge-ok' : 'badge-warn');
      txBadge.textContent = tx.online
        ? 'Transcription MCP: Online'
        : (tx.ready ? 'Transcription MCP: Local GPU Ready' : 'Transcription MCP: Offline');
    }
    if (txBtn) txBtn.disabled = !tx.ready || !STATE.cloneRefAudio;
  }

  function pullSelectedCloneModel() {
    const sz = document.getElementById('clone-model-select')?.value || '1.7b';
    pullModel('qwen3', sz + '-base');
  }

  function initCloneDropzone() {
    const dz = document.getElementById('clone-dropzone');
    if (!dz) return;
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('drag-over'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('drag-over'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault();
      dz.classList.remove('drag-over');
      if (e.dataTransfer?.files?.length) handleCloneFilePicked(e.dataTransfer.files);
    });
  }

  async function handleCloneFilePicked(files) {
    const file = files && files[0];
    if (!file) return;
    if (file.size > 25 * 1024 * 1024) {
      showToast('Reference clip exceeds 25 MB limit.', true);
      return;
    }
    showMokugyo('Uploading Reference Audio Clip...', file.name);
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = '';
      const chunk = 0x8000;
      for (let i = 0; i < bytes.length; i += chunk) {
        bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
      }
      const b64 = btoa(bin);
      const res = await api('/api/v1/reference/upload', 'POST', { filename: file.name, data_base64: b64 });
      setActiveCloneClip(res);
      await refreshReferenceClips();
      showToast('Uploaded reference clip: ' + res.filename);
    } catch (e) {
      showToast('Upload error: ' + e.message, true);
    } finally {
      hideMokugyo();
      const inp = document.getElementById('clone-file-input');
      if (inp) inp.value = '';
    }
  }

  function selectSavedReferenceClip(filename) {
    if (!filename) return;
    const found = STATE.referenceClips.find(c => c.filename === filename);
    if (found) setActiveCloneClip(found);
  }

  function setActiveCloneClip(clip) {
    STATE.cloneRefAudio = clip.filename || clip.path || '';
    STATE.cloneRefUrl = clip.url || ('/api/v1/reference/' + encodeURIComponent(clip.filename));
    STATE.cloneRefFilename = clip.filename || clip.path || 'reference.wav';
    STATE.cloneRefDuration = clip.duration_seconds;

    document.getElementById('clone-ref-preview-box')?.classList.remove('hidden');
    const fnEl = document.getElementById('clone-ref-filename');
    if (fnEl) fnEl.textContent = STATE.cloneRefFilename;
    const durEl = document.getElementById('clone-ref-duration');
    if (durEl) {
      const d = clip.duration_seconds;
      durEl.textContent = d != null ? `${Number(d).toFixed(1)}s` : 'Ready';
      durEl.className = 'badge ' + (d != null && d < 2.5 ? 'badge-warn' : 'badge-cyan');
    }
    const audioEl = document.getElementById('clone-ref-audio-el');
    if (audioEl) {
      audioEl.src = STATE.cloneRefUrl;
      computePeaksFromUrl(STATE.cloneRefUrl).then(peaks => {
        STATE.refPeaks = peaks;
        drawWaveCanvas('clone-ref-canvas', STATE.refPeaks, getRefProgress());
      }).catch(() => {});
    }
    updateCloneBannerStatus();
  }

  function clearCloneReference() {
    STATE.cloneRefAudio = '';
    STATE.cloneRefUrl = '';
    STATE.cloneRefFilename = '';
    STATE.refPeaks = [];
    const audioEl = document.getElementById('clone-ref-audio-el');
    if (audioEl) { audioEl.pause(); audioEl.removeAttribute('src'); }
    document.getElementById('clone-ref-preview-box')?.classList.add('hidden');
    const sel = document.getElementById('clone-saved-select');
    if (sel) sel.value = '';
    updateCloneBannerStatus();
  }

  function toggleRefAudioPlay() {
    const el = document.getElementById('clone-ref-audio-el');
    const btn = document.getElementById('btn-ref-play');
    if (!el || !el.src) return;
    if (el.paused) {
      el.play().catch(err => showToast('Playback failed: ' + err.message, true));
      if (btn) btn.textContent = 'Pause Clip';
    } else {
      el.pause();
      if (btn) btn.textContent = 'Play Clip';
    }
  }

  function encodePcmWav(floatSamples, sampleRate) {
    const buf = new ArrayBuffer(44 + floatSamples.length * 2);
    const view = new DataView(buf);
    const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + floatSamples.length * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, floatSamples.length * 2, true);
    let offset = 44;
    for (let i = 0; i < floatSamples.length; i++) {
      const s = Math.max(-1, Math.min(1, floatSamples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
      offset += 2;
    }
    return new Blob([buf], { type: 'audio/wav' });
  }

  async function toggleMicRecording() {
    const btn = document.getElementById('btn-mic-record');
    if (micRec && micRec.active) {
      micRec.stop();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      showToast('Microphone capture requires HTTPS origin and browser media permissions.', true);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      let totalSamples = 0;
      const startTs = Date.now();
      proc.onaudioprocess = (ev) => {
        const data = ev.inputBuffer.getChannelData(0);
        chunks.push(new Float32Array(data));
        totalSamples += data.length;
        const sec = ((Date.now() - startTs) / 1000).toFixed(1);
        if (btn) btn.textContent = `Stop Rec (${sec}s)`;
      };
      src.connect(proc);
      proc.connect(ctx.destination);
      if (btn) { btn.classList.add('btn-danger'); btn.textContent = 'Stop Rec (0.0s)'; }
      micRec = {
        active: true,
        stop: async () => {
          micRec.active = false;
          proc.disconnect();
          src.disconnect();
          stream.getTracks().forEach(t => t.stop());
          const sr = ctx.sampleRate;
          await ctx.close().catch(() => {});
          if (btn) { btn.classList.remove('btn-danger'); btn.textContent = 'Record Mic'; }
          const merged = new Float32Array(totalSamples);
          let off = 0;
          for (const c of chunks) { merged.set(c, off); off += c.length; }
          const wavBlob = encodePcmWav(merged, sr);
          const file = new File([wavBlob], `mic-ref-${Date.now()}.wav`, { type: 'audio/wav' });
          await handleCloneFilePicked([file]);
        }
      };
    } catch (e) {
      showToast('Microphone error: ' + e.message, true);
    }
  }

  async function transcribeReferenceClip() {
    if (!STATE.cloneRefAudio) {
      showToast('Upload or select a reference clip first.', true);
      return;
    }
    showMokugyo('Transcribing Reference Clip...', "Running Roshi's Transcription MCP local ASR");
    try {
      const res = await api('/api/v1/reference/transcribe', 'POST', { ref_audio: STATE.cloneRefAudio });
      const ta = document.getElementById('clone-ref-text');
      if (ta) ta.value = res.text || '';
      showToast(`Transcribed reference clip via ${res.engine || 'Transcription MCP'}.`);
    } catch (e) {
      showToast('Transcription error: ' + e.message, true);
    } finally {
      hideMokugyo();
    }
  }

  /* ── Waveform Decoding & Canvas Drawing ───────────────────────────── */
  function getAudioCtx() {
    if (!audioCtxShared) audioCtxShared = new (window.AudioContext || window.webkitAudioContext)();
    return audioCtxShared;
  }

  async function computePeaksFromUrl(url) {
    const res = await fetch(url, { headers: bearerHeaders() });
    if (!res.ok) return [];
    const buf = await res.arrayBuffer();
    const ctx = getAudioCtx();
    const decoded = await ctx.decodeAudioData(buf);
    const chan = decoded.getChannelData(0);
    const bins = 120;
    const step = Math.max(1, Math.floor(chan.length / bins));
    const peaks = [];
    for (let i = 0; i < bins; i++) {
      let maxV = 0;
      const start = i * step;
      const end = Math.min(chan.length, start + step);
      for (let j = start; j < end; j++) {
        const v = Math.abs(chan[j]);
        if (v > maxV) maxV = v;
      }
      peaks.push(maxV);
    }
    return peaks;
  }

  function drawWaveCanvas(canvasId, peaks, progress = 0) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(120, Math.round(rect.width || 300));
    const h = Math.max(40, Math.round(rect.height || 70));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w; canvas.height = h;
    }
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    const data = peaks && peaks.length ? peaks : Array.from({ length: 80 }, (_, i) => 0.14 + 0.08 * Math.sin(i * 0.4));
    const barW = Math.max(2, (w / data.length) - 1.5);
    const mid = h / 2;
    for (let i = 0; i < data.length; i++) {
      const x = (i / data.length) * w;
      const ratio = i / data.length;
      const amp = Math.max(0.08, Math.min(1.0, data[i])) * (h * 0.44);
      ctx.fillStyle = ratio <= progress ? '#d4a853' : (peaks && peaks.length ? 'rgba(56, 189, 248, 0.48)' : 'rgba(147, 167, 194, 0.22)');
      ctx.fillRect(x, mid - amp, barW, amp * 2);
    }
    if (progress > 0 && progress < 1) {
      ctx.fillStyle = '#fde68a';
      ctx.fillRect(progress * w - 1, 0, 2, h);
    }
  }

  function getOutputProgress() {
    const el = document.getElementById('output-audio-el');
    if (!el || !el.duration) return 0;
    return Math.min(1, Math.max(0, el.currentTime / el.duration));
  }
  function getRefProgress() {
    const el = document.getElementById('clone-ref-audio-el');
    if (!el || !el.duration) return 0;
    return Math.min(1, Math.max(0, el.currentTime / el.duration));
  }

  (function wireWavePlayers() {
    const outEl = document.getElementById('output-audio-el');
    const outCanvas = document.getElementById('output-wave-canvas');
    if (outEl) {
      const syncOut = () => {
        const cur = fmtSec(outEl.currentTime || 0);
        const tot = fmtSec(outEl.duration || STATE.outputTrack?.duration_seconds || 0);
        const ro = document.getElementById('player-time-readout');
        if (ro) ro.textContent = `${cur} / ${tot}`;
        const pb = document.getElementById('btn-out-play');
        if (pb) pb.textContent = outEl.paused ? 'Play' : 'Pause';
        drawWaveCanvas('output-wave-canvas', STATE.outputPeaks, getOutputProgress());
      };
      outEl.addEventListener('timeupdate', syncOut);
      outEl.addEventListener('ended', syncOut);
      outEl.addEventListener('pause', syncOut);
      outEl.addEventListener('play', syncOut);
      outEl.addEventListener('loadedmetadata', syncOut);
    }
    if (outCanvas && outEl) {
      outCanvas.addEventListener('click', (e) => {
        if (!outEl.duration) return;
        const r = outCanvas.getBoundingClientRect();
        const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
        outEl.currentTime = frac * outEl.duration;
      });
    }
    const refEl = document.getElementById('clone-ref-audio-el');
    const refCanvas = document.getElementById('clone-ref-canvas');
    if (refEl) {
      const syncRef = () => {
        const btn = document.getElementById('btn-ref-play');
        if (btn) btn.textContent = refEl.paused ? 'Play Clip' : 'Pause Clip';
        drawWaveCanvas('clone-ref-canvas', STATE.refPeaks, getRefProgress());
      };
      refEl.addEventListener('timeupdate', syncRef);
      refEl.addEventListener('ended', syncRef);
      refEl.addEventListener('pause', syncRef);
    }
    if (refCanvas && refEl) {
      refCanvas.addEventListener('click', (e) => {
        if (!refEl.duration) return;
        const r = refCanvas.getBoundingClientRect();
        const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
        refEl.currentTime = frac * refEl.duration;
      });
    }
  })();

  /* ── Studio Payload & Synthesis Actions ───────────────────────────── */
  function buildStudioPayload() {
    const text = document.getElementById('studio-text')?.value || '';
    const clean_markdown = Boolean(document.getElementById('studio-clean-md')?.checked);
    const speed = parseFloat(document.getElementById('studio-speed')?.value || '1.05') || 1.05;
    const language = document.getElementById('studio-language')?.value || 'auto';
    const audio_format = document.getElementById('studio-format')?.value || 'wav';
    const chime = document.getElementById('studio-chime')?.value || '';
    const device = document.getElementById('studio-device')?.value || '';
    const allow_fallback = Boolean(document.getElementById('studio-allow-fallback')?.checked);

    const payload = {
      text,
      clean_markdown,
      speed,
      language: language === 'auto' ? '' : language,
      audio_format,
      chime,
      device: device || null,
      allow_fallback
    };

    if (STATE.mode === 'fast') {
      if (STATE.fastEngine === 'kokoro') {
        payload.profile = 'fast';
        payload.voice = STATE.blendEnabled ? computeBlendSpec() : (STATE.selectedKokoroVoice || 'af_heart');
        const kv = document.getElementById('studio-kokoro-variant')?.value || 'auto';
        if (kv !== 'auto') payload.kokoro_variant = kv;
      } else if (STATE.fastEngine === 'magpie') {
        payload.profile = 'magpie';
        payload.voice = STATE.selectedMagpieVoice || 'Aria';
      } else {
        payload.profile = 'instant';
        payload.voice = document.getElementById('instant-voice-select')?.value || '';
      }
    } else if (STATE.mode === 'quality') {
      payload.profile = 'quality';
      payload.quality_model = document.getElementById('quality-model-select')?.value || '1.7b';
      payload.voice = STATE.selectedQwenSpeaker || 'Ryan';
      payload.instruct = document.getElementById('quality-instruct')?.value || '';
    } else if (STATE.mode === 'design') {
      payload.profile = 'design';
      payload.quality_model = '1.7b';
      payload.voice_description = document.getElementById('design-description')?.value || '';
    } else if (STATE.mode === 'clone') {
      payload.profile = 'clone';
      payload.quality_model = document.getElementById('clone-model-select')?.value || '1.7b';
      payload.ref_audio = STATE.cloneRefAudio || '';
      payload.ref_text = document.getElementById('clone-ref-text')?.value || '';
    }
    return payload;
  }

  async function runGenerateAudio(alsoSpeak = false) {
    const payload = buildStudioPayload();
    if (!payload.text.trim()) {
      showToast('Enter some speech text first.', true);
      return;
    }
    if (payload.profile === 'clone' && !payload.ref_audio) {
      showToast('Voice Cloning requires a reference audio clip (ref_audio).', true);
      return;
    }
    if (payload.profile === 'design' && !payload.voice_description?.trim()) {
      showToast('Voice Design requires a voice description.', true);
      return;
    }
    showMokugyo(
      alsoSpeak ? 'Generating & Speaking Locally...' : 'Generating Speech Audio File...',
      `Profile: ${payload.profile} · Format: ${payload.audio_format.toUpperCase()}`
    );
    try {
      payload.play = alsoSpeak;
      const res = await api('/generate', 'POST', payload);
      await refreshGeneratedHistory();
      const audioUrl = res.audio_url || (res.file?.path ? ('/api/v1/generated/' + encodeURIComponent(res.file.path.split(/[\\/]/).pop())) : '');
      if (audioUrl) {
        await loadOutputTrack({
          url: audioUrl,
          download_url: audioUrl + '?download=1',
          filename: res.file?.path?.split(/[\\/]/).pop() || 'generated.' + payload.audio_format,
          path: res.file?.path || '',
          engine: res.engine,
          profile: res.profile,
          voice: res.voice,
          model: res.model,
          format: res.file?.format || payload.audio_format,
          duration_seconds: res.file?.duration_seconds,
          synthesis_seconds: res.synthesis_seconds,
          fallback_note: res.fallback_note
        }, !alsoSpeak);
      }
      if (res.fallback_note) showToast(res.fallback_note);
      else showToast(`Generated ${res.file?.duration_seconds || ''}s audio via ${res.engine} in ${res.synthesis_seconds}s.`);
      await refreshModelsOnly();
    } catch (e) {
      handleSynthesisError(e);
    } finally {
      hideMokugyo();
    }
  }

  async function runSpeakLive() {
    const payload = buildStudioPayload();
    if (!payload.text.trim()) {
      showToast('Enter some speech text first.', true);
      return;
    }
    if (payload.profile === 'clone' && !payload.ref_audio) {
      showToast('Voice Cloning requires a reference audio clip.', true);
      return;
    }
    showMokugyo('Synthesizing for Host Speakers...', `Profile: ${payload.profile}`);
    try {
      const res = await api('/speak', 'POST', payload);
      if (res.status === 'suppressed') {
        showToast(`Speech suppressed (${res.reason}).`, true);
      } else {
        showToast(res.fallback_note || `Speaking on host speakers via ${res.engine} (${res.synthesis_seconds}s).`);
      }
      await refreshModelsOnly();
    } catch (e) {
      handleSynthesisError(e);
    } finally {
      hideMokugyo();
    }
  }

  async function runBrowserAudition(customPayload = null) {
    const payload = customPayload || buildStudioPayload();
    if (!payload.text?.trim()) {
      payload.text = "Hello, this is a preview of Roshi's Speech Studio running locally.";
    }
    if (payload.profile === 'clone' && !payload.ref_audio) {
      showToast('Select a reference clip to preview voice cloning.', true);
      return;
    }
    showMokugyo('Rendering Browser Preview...', `Profile: ${payload.profile}`);
    try {
      const res = await fetch('/api/v1/audition', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...bearerHeaders() },
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        const err = new Error(errData.error || errData.agent_guidance || ('HTTP ' + res.status));
        err.payload = errData;
        throw err;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const eng = res.headers.get('X-Speech-Engine') || payload.profile;
      const mdl = res.headers.get('X-Speech-Model') || '';
      const dur = parseFloat(res.headers.get('X-Speech-Duration') || '0');
      const lat = parseFloat(res.headers.get('X-Speech-Latency') || '0');
      const fb = res.headers.get('X-Speech-Fallback') || '';
      await loadOutputTrack({
        url,
        download_url: '',
        filename: 'Browser Preview (Unsaved)',
        engine: eng,
        profile: payload.profile,
        voice: payload.voice || '',
        model: mdl,
        format: 'wav',
        duration_seconds: dur,
        synthesis_seconds: lat,
        fallback_note: fb
      }, true);
      if (fb) showToast(fb);
    } catch (e) {
      handleSynthesisError(e);
    } finally {
      hideMokugyo();
    }
  }

  function handleSynthesisError(e) {
    const p = e.payload;
    if (p && p.status === 'missing_dependencies') {
      showToast(`Missing dependencies for ${p.profile}: ${p.agent_guidance || e.message}`, true);
    } else {
      showToast('Synthesis error: ' + e.message, true);
    }
  }

  function auditionVoice(profile, voice, language) {
    const sample = language && language.toLowerCase().startsWith('ja')
      ? 'こんにちは。ローカル音声合成のテストです。'
      : language && (language.toLowerCase().startsWith('zh') || language.toLowerCase().startsWith('cmn'))
      ? '你好，这是本地语音合成的测试。'
      : `Hello, this is ${voice} speaking locally in Roshi's Speech Studio.`;
    runBrowserAudition({
      text: sample,
      profile,
      voice,
      language: language || '',
      speed: parseFloat(document.getElementById('studio-speed')?.value || '1.0') || 1.0,
      allow_fallback: false
    });
  }

  function auditionBlend() {
    const spec = computeBlendSpec();
    runBrowserAudition({
      text: `Testing custom Kokoro voice blend: ${spec}.`,
      profile: 'fast',
      voice: spec,
      speed: parseFloat(document.getElementById('studio-speed')?.value || '1.05') || 1.05,
      allow_fallback: false
    });
  }

  async function previewSelectedChime() {
    const chime = document.getElementById('studio-chime')?.value || 'ping';
    if (!chime) { showToast('Select a chime first.'); return; }
    try {
      const audio = new Audio('/api/v1/chime/preview?name=' + encodeURIComponent(chime) + '&t=' + Date.now());
      await audio.play();
    } catch (e) {
      showToast('Chime preview error: ' + e.message, true);
    }
  }

  async function stopHostPlayback() {
    try {
      await api('/stop', 'POST', { clear_queue: true });
      const outEl = document.getElementById('output-audio-el');
      if (outEl) outEl.pause();
      showToast('Stopped active playback.');
    } catch (e) {
      showToast('Stop error: ' + e.message, true);
    }
  }

  /* ── Output Deck & History ────────────────────────────────────────── */
  async function loadOutputTrack(item, autoplay = false) {
    STATE.outputTrack = item;
    const el = document.getElementById('output-audio-el');
    if (el) {
      el.src = item.url;
      el.load();
    }
    const badge = document.getElementById('player-engine-badge');
    if (badge) {
      badge.className = 'badge badge-cyan';
      badge.textContent = item.engine ? `${item.engine}${item.format ? ' · ' + item.format.toUpperCase() : ''}` : 'Loaded';
    }
    document.getElementById('player-track-title').textContent = item.filename || 'Generated Audio';
    const metaParts = [];
    if (item.voice) metaParts.push('Voice: ' + item.voice);
    if (item.model) metaParts.push('Model: ' + item.model);
    if (item.duration_seconds != null) metaParts.push(Number(item.duration_seconds).toFixed(2) + 's');
    if (item.synthesis_seconds != null) metaParts.push('Gen ' + Number(item.synthesis_seconds).toFixed(2) + 's');
    document.getElementById('player-track-meta').textContent = metaParts.join(' · ') || 'Ready for playback';

    ['btn-out-play', 'btn-out-back', 'btn-out-fwd'].forEach(id => {
      const b = document.getElementById(id);
      if (b) b.disabled = false;
    });
    const spkBtn = document.getElementById('btn-out-speakers');
    if (spkBtn) spkBtn.disabled = !item.path;
    const dl = document.getElementById('btn-out-download');
    if (dl) {
      if (item.download_url) {
        dl.href = item.download_url;
        dl.download = item.filename || 'speech.wav';
        dl.classList.remove('hidden');
      } else {
        dl.classList.add('hidden');
      }
    }
    renderHistoryList();
    try {
      STATE.outputPeaks = await computePeaksFromUrl(item.url);
      drawWaveCanvas('output-wave-canvas', STATE.outputPeaks, getOutputProgress());
    } catch {}
    if (autoplay && el) {
      el.play().catch(() => {});
    }
  }

  function toggleOutputPlay() {
    const el = document.getElementById('output-audio-el');
    if (!el || !el.src) return;
    if (el.paused) el.play().catch(e => showToast('Play error: ' + e.message, true));
    else el.pause();
  }

  function skipOutputAudio(delta) {
    const el = document.getElementById('output-audio-el');
    if (!el || !el.duration) return;
    el.currentTime = Math.max(0, Math.min(el.duration, el.currentTime + delta));
  }

  async function playLoadedOnSpeakers() {
    if (!STATE.outputTrack?.path) return;
    try {
      await api('/play', 'POST', { audio_path: STATE.outputTrack.path });
      showToast('Queued on host speakers: ' + STATE.outputTrack.filename);
    } catch (e) {
      showToast('Speaker play error: ' + e.message, true);
    }
  }

  function renderHistoryList() {
    const wrap = document.getElementById('history-list');
    if (!wrap) return;
    const q = (document.getElementById('history-filter')?.value || '').trim().toLowerCase();
    const items = (STATE.generated || []).filter(it => {
      if (!q) return true;
      return [it.filename, it.voice, it.engine, it.model, it.text_preview].some(v => String(v || '').toLowerCase().includes(q));
    });
    wrap.innerHTML = items.map(it => {
      const active = STATE.outputTrack?.filename === it.filename;
      return `
        <div class="history-item ${active ? 'active' : ''}" onclick='loadOutputTrack(${JSON.stringify(it).replace(/'/g, "&#39;")}, false)'>
          <div class="row-between">
            <strong style="font-size:0.78rem;color:var(--gold-bright);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:190px;">${esc(it.filename)}</strong>
            <span class="badge">${esc((it.format || '').toUpperCase())}${it.duration_seconds != null ? ' · ' + Number(it.duration_seconds).toFixed(1) + 's' : ''}</span>
          </div>
          <div class="muted" style="font-size:0.72rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
            ${esc(it.text_preview || (it.engine ? it.engine + ' · ' + it.voice : fmtBytes(it.size_bytes)))}
          </div>
          <div class="row-between" style="margin-top:2px;">
            <span class="muted" style="font-size:0.69rem;">${esc(it.engine || 'audio')}${it.voice ? ' · ' + esc(it.voice) : ''}</span>
            <div class="row">
              <a class="btn-sm badge badge-cyan" href="${esc(it.download_url)}" download="${esc(it.filename)}" onclick="event.stopPropagation()">Save</a>
              <button type="button" class="btn-sm btn-danger" onclick="event.stopPropagation();confirmDeleteGenerated('${esc(it.filename)}')" aria-label="Delete ${esc(it.filename)}">&times;</button>
            </div>
          </div>
        </div>
      `;
    }).join('') || '<div class="muted" style="font-size:0.78rem;">No generated files in ~/RoshiSpeech/generated/ yet.</div>';
  }

  function confirmDeleteGenerated(filename) {
    openConfirmDialog(`Delete generated file "${filename}" from ~/RoshiSpeech/generated/?`, async () => {
      await api('/api/v1/generated/' + encodeURIComponent(filename), 'DELETE');
      await refreshGeneratedHistory();
      showToast('Deleted ' + filename);
    });
  }

  /* ── Models, Pulls, Warm Load / Unload & Model Manager VRAM ───────── */
  async function pullModel(engine, modelId) {
    showMokugyo(`Pulling ${modelId} (${engine})...`, 'Downloading weights locally (this may take a minute for large models)');
    try {
      const start = await api('/api/v1/models/pull', 'POST', { engine, model_id: modelId });
      if (start.job_id) {
        for (let i = 0; i < 600; i++) {
          await new Promise(r => setTimeout(r, 1500));
          const st = await api('/api/v1/models/pull/status?job_id=' + encodeURIComponent(start.job_id));
          if (st.status === 'ok') {
            showToast(`Installed ${modelId} (${engine})!`);
            break;
          }
          if (st.status === 'error') {
            throw new Error(st.error || 'Model pull failed');
          }
        }
      } else {
        showToast(`Installed ${modelId} (${engine})!`);
      }
      await refreshModelsOnly();
    } catch (e) {
      showToast('Pull error: ' + e.message, true);
    } finally {
      hideMokugyo();
    }
  }

  async function warmLoadModel(engine, modelId, reclaimVram = false) {
    showMokugyo(`Warm-Loading ${modelId} (${engine})...`, 'Coordinating GPU VRAM with Model Manager');
    try {
      const res = await api('/api/v1/models/load', 'POST', { engine, model_id: modelId, reclaim_vram: reclaimVram });
      if (res.status === 'insufficient_vram') {
        hideMokugyo();
        showToast('GPU VRAM is tight — opening Model Manager coordination options.', true);
        openVramModal(res);
        return;
      }
      showToast(`Warm-loaded ${modelId} (${engine})${res.load_seconds ? ' in ' + res.load_seconds + 's' : ''}.`);
      await refreshModelsOnly();
    } catch (e) {
      showToast('Warm-load error: ' + e.message, true);
    } finally {
      hideMokugyo();
    }
  }

  async function unloadModel(engine) {
    try {
      await api('/api/v1/models/unload', 'POST', { engine });
      showToast(`Unloaded ${engine} from memory.`);
      await refreshModelsOnly();
    } catch (e) {
      showToast('Unload error: ' + e.message, true);
    }
  }

  function unloadQwenVram() { return unloadModel('qwen3'); }

  async function openVramModal(conflict = null) {
    const dlg = document.getElementById('dlg-vram');
    const body = document.getElementById('dlg-vram-body');
    if (!dlg || !body) return;
    body.innerHTML = '<div class="muted">Querying Roshi Model Manager &amp; GPU VRAM...</div>';
    dlg.showModal();
    try {
      const st = await api('/api/v1/studio/state');
      STATE.studio = st;
      const mm = st.model_manager || {};
      const gpu = st.gpu || {};
      const tot = mm.vram_total_mb || gpu.gpu_vram_mib || 0;
      const used = mm.vram_used_mb ?? gpu.gpu_vram_used_mib ?? 0;
      const free = mm.vram_free_mb ?? gpu.gpu_vram_free_mib ?? 0;
      const inst = mm.managed_instances || [];
      let reclaimPreview = null;
      if (mm.online) {
        try { reclaimPreview = await api('/api/v1/vram/reclaim', 'POST', { dry_run: true }); } catch {}
      }
      body.innerHTML = `
        <div class="box">
          <span class="box-title">${esc(gpu.gpu_name || 'GPU Status')}</span>
          <div>Total: <code>${esc(tot)} MiB</code> &bull; Used: <code>${esc(used)} MiB</code> &bull; Free: <code>${esc(free)} MiB</code></div>
          <div style="margin-top:4px;">Model Manager: <a href="https://roshi.models.local/" target="_blank" rel="noopener">https://roshi.models.local/</a> (${mm.online ? 'Online' : 'Offline'})</div>
        </div>
        ${conflict ? `<div class="box" style="border-color:var(--warn);"><strong>Insufficient Free VRAM for ${esc(conflict.model_id)}</strong><div>Needed: ${esc(conflict.needed_vram_mb)} MiB vs Free: ${esc(conflict.vram_free_mb)} MiB</div></div>` : ''}
        <div class="box">
          <span class="box-title">Active Qwen3-TTS Speech Worker</span>
          <div>${st.qwen_warm_state?.warm ? `Loaded: <code>${esc(st.qwen_warm_state.loaded_model_id || 'worker')}</code> on <code>${esc(st.qwen_warm_state.device)}</code>` : 'Idle (0 MiB speech VRAM held)'}</div>
          <div class="row" style="margin-top:8px;">
            <button type="button" class="btn-sm btn-cyan" onclick="unloadQwenVram().then(()=>openVramModal())">Unload Qwen3-TTS</button>
          </div>
        </div>
        <div class="box">
          <span class="box-title">Managed Instances in Model Manager (${inst.length})</span>
          ${inst.length ? inst.map(i => `<div class="model-mini-row"><span>${esc(i.model_name || i.model_id)} (${esc(i.runner_id)})</span><span class="mono">${esc(i.measured_vram_mb || i.estimated_vram_mb || '?')} MiB</span></div>`).join('') : '<div class="muted">None active.</div>'}
          ${reclaimPreview ? `<div class="muted" style="margin-top:6px;">Reclaim preview available via Model Manager.</div>` : ''}
          <div class="row" style="margin-top:8px;">
            ${mm.online ? `<button type="button" class="btn-sm btn-gold" onclick="executeVramReclaim('${esc(conflict?.model_alias || '')}')">Reclaim Idle VRAM${conflict ? ' &amp; Retry Load' : ''}</button>` : ''}
            <a class="btn-sm badge badge-cyan" href="https://roshi.models.local/" target="_blank" rel="noopener">Open Model Manager</a>
          </div>
        </div>
      `;
    } catch (e) {
      body.innerHTML = `<div class="muted">Error querying VRAM: ${esc(e.message)}</div>`;
    }
  }

  async function executeVramReclaim(retryAlias = '') {
    try {
      await api('/api/v1/vram/reclaim', 'POST', { dry_run: false, unload_managed: true, unload_ollama: true });
      document.getElementById('dlg-vram')?.close();
      showToast('Reclaimed idle VRAM via Model Manager.');
      await refreshModelsOnly();
      if (retryAlias) await warmLoadModel('qwen3', retryAlias, false);
    } catch (e) {
      showToast('VRAM reclaim error: ' + e.message, true);
    }
  }

  function renderModelsEverywhere() {
    const st = STATE.studio;
    if (!st) return;
    const gpu = st.gpu || {};
    const mm = st.model_manager || {};
    const tot = mm.vram_total_mb || gpu.gpu_vram_mib || 0;
    const used = mm.vram_used_mb ?? gpu.gpu_vram_used_mib ?? 0;
    const free = mm.vram_free_mb ?? gpu.gpu_vram_free_mib ?? (tot ? Math.max(0, tot - used) : 0);
    const pct = tot > 0 ? Math.min(100, Math.round((used / tot) * 100)) : 0;

    // Topbar GPU & Warm pills
    const topVram = document.getElementById('top-vram-pill');
    if (topVram) {
      topVram.textContent = gpu.has_nvidia_gpu
        ? `${(gpu.gpu_name || 'GPU').replace('NVIDIA GeForce ', '').replace(' Laptop GPU', '')} · ${(used / 1024).toFixed(1)}/${(tot / 1024).toFixed(0)} GB`
        : 'CPU Only';
    }
    const kokWarm = st.kokoro_warm_state?.warm;
    const qwenWarm = st.qwen_warm_state?.warm;
    const qwenAlias = st.qwen_warm_state?.loaded_alias;
    const topWarm = document.getElementById('top-warm-pill');
    if (topWarm) {
      topWarm.className = 'badge ' + ((kokWarm || qwenWarm) ? 'badge-ok' : '');
      topWarm.textContent = `Kokoro: ${kokWarm ? (st.kokoro_warm_state.variant || 'Warm') : 'Idle'} · Qwen3: ${qwenWarm ? (qwenAlias || 'Warm') : 'Idle'}`;
    }

    // Left rail GPU box
    const lvd = document.getElementById('left-vram-detail');
    if (lvd) {
      lvd.innerHTML = gpu.has_nvidia_gpu
        ? `<strong>${esc(gpu.gpu_name)}</strong><br/>Used ${(used / 1024).toFixed(1)} GB / Free ${(free / 1024).toFixed(1)} GB (${pct}%) &bull; MM: ${mm.online ? 'Synced' : 'Local'}`
        : 'No NVIDIA GPU detected (Kokoro ONNX + OS speech active)';
    }
    const lvf = document.getElementById('left-vram-fill');
    if (lvf) lvf.style.width = pct + '%';

    // Left rail compact engines list
    const kok = st.engines?.fast || {};
    const mag = st.engines?.magpie || {};
    const qwen = st.engines?.quality || {};
    const sysE = st.engines?.instant || {};
    const qDetails = qwen.model_details || {};
    const kokVars = kok.variants || [];

    const leftEng = document.getElementById('left-engines-list');
    if (leftEng) {
      leftEng.innerHTML = `
        <div class="engine-card ${kokWarm ? 'is-warm' : ''}">
          <div class="row-between">
            <strong style="font-size:0.80rem;color:var(--gold-bright);">Kokoro-82M ONNX</strong>
            <span class="badge ${kokWarm ? 'badge-ok' : (kok.ready ? 'badge-cyan' : 'badge-warn')}">${kokWarm ? 'Warm (' + esc(st.kokoro_warm_state.variant) + ')' : (kok.ready ? 'Ready' : 'Setup')}</span>
          </div>
          <div class="row">
            ${kokVars.map(v => {
              const active = st.kokoro_warm_state?.variant === v.variant;
              return v.installed
                ? `<button type="button" class="btn-sm ${active ? 'btn-ok' : ''}" onclick="warmLoadModel('kokoro','${esc(v.variant)}')" title="Warm load ${esc(v.label)}">${esc(v.variant.toUpperCase())}${active ? ' ✓' : ''}</button>`
                : `<button type="button" class="btn-sm" onclick="pullModel('kokoro','${esc(v.variant)}')" title="Download ${esc(v.label)} (${v.approx_mb} MB)">Pull ${esc(v.variant.toUpperCase())}</button>`;
            }).join('')}
          </div>
        </div>

        <div class="engine-card">
          <div class="row-between">
            <strong style="font-size:0.80rem;color:var(--gold-bright);">NVIDIA Magpie 357M</strong>
            <span class="badge ${mag.ready ? 'badge-cyan' : 'badge-warn'}">${mag.ready ? 'CUDA C++ Ready' : 'Not Pulled'}</span>
          </div>
          ${!mag.ready ? `<button type="button" class="btn-sm btn-gold" onclick="pullModel('magpie','magpie')">Pull Magpie</button>` : '<div class="muted" style="font-size:0.72rem;">5 voices &bull; 10 languages &bull; 0 idle VRAM</div>'}
        </div>

        <div class="engine-card ${qwenWarm ? 'is-warm' : ''}">
          <div class="row-between">
            <strong style="font-size:0.80rem;color:var(--gold-bright);">Qwen3-TTS GPU</strong>
            <span class="badge ${qwenWarm ? 'badge-ok' : (qwen.ready ? 'badge-cyan' : 'badge-warn')}">${qwenWarm ? 'VRAM: ' + esc(qwenAlias) : (qwen.cuda_available ? 'CUDA Ready' : 'Not Installed')}</span>
          </div>
          ${Object.values(qDetails).map(m => {
            const loaded = qwenWarm && qwenAlias === m.alias;
            return `
              <div class="model-mini-row ${loaded ? 'is-loaded' : ''}">
                <div style="min-width:0;">
                  <div style="font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(m.alias)}</div>
                  <div class="muted" style="font-size:0.68rem;">${m.supports_cloning ? 'Cloning' : (m.supports_design ? 'VoiceDesign' : 'CustomVoice')} &bull; ~${(m.estimated_vram_mb / 1024).toFixed(1)} GB VRAM</div>
                </div>
                <div class="row" style="flex-shrink:0;">
                  ${m.cached
                    ? (loaded
                        ? `<button type="button" class="btn-sm btn-danger" onclick="unloadQwenVram()">Unload</button>`
                        : `<button type="button" class="btn-sm btn-cyan" onclick="warmLoadModel('qwen3','${esc(m.alias)}')">Load</button>`)
                    : `<button type="button" class="btn-sm btn-gold" onclick="pullModel('qwen3','${esc(m.alias)}')">Pull</button>`}
                </div>
              </div>
            `;
          }).join('')}
        </div>

        <div class="engine-card">
          <div class="row-between">
            <strong style="font-size:0.80rem;">OS Instant</strong>
            <span class="badge ${sysE.ready ? 'badge-ok' : 'badge-warn'}">${esc(sysE.engine || 'OS')}</span>
          </div>
        </div>
      `;
    }

    // Full Models View (panel-models)
    const gpuOver = document.getElementById('models-gpu-overview');
    if (gpuOver) {
      gpuOver.innerHTML = `
        <div class="box">
          <span class="box-title">Primary GPU</span>
          <div style="font-weight:700;color:var(--gold-bright);">${esc(gpu.gpu_name || 'No NVIDIA GPU')}</div>
          <div class="muted">Driver ${esc(gpu.driver_version || 'N/A')} &bull; Temp ${gpu.gpu_temperature_c != null ? gpu.gpu_temperature_c + '°C' : 'N/A'} &bull; Util ${gpu.gpu_utilization_pct != null ? gpu.gpu_utilization_pct + '%' : 'N/A'}</div>
        </div>
        <div class="box">
          <span class="box-title">VRAM Allocation</span>
          <div>Used <code>${esc(used)} MiB</code> / Total <code>${esc(tot)} MiB</code> (Free <code>${esc(free)} MiB</code>)</div>
          <div class="vram-bar-track"><div class="vram-bar-fill" style="width:${pct}%"></div></div>
        </div>
        <div class="box">
          <span class="box-title">Roshi Model Manager</span>
          <div>Status: <span class="badge ${mm.online ? 'badge-ok' : 'badge-warn'}">${mm.online ? 'Online' : 'Offline'}</span></div>
          <div class="muted" style="margin-top:4px;">Active Qwen3 Worker: <code>${esc(st.qwen_warm_state?.loaded_model_id || 'Idle (0 MiB)')}</code></div>
        </div>
      `;
    }

    const mkGrid = document.getElementById('models-kokoro-grid');
    if (mkGrid) {
      mkGrid.innerHTML = kokVars.map(v => {
        const active = st.kokoro_warm_state?.variant === v.variant;
        return `
          <div class="box">
            <div class="row-between" style="margin-bottom:6px;">
              <strong style="color:var(--gold-bright);">${esc(v.label)}</strong>
              <span class="badge ${active ? 'badge-ok' : (v.installed ? 'badge-cyan' : 'badge-warn')}">${active ? 'Warm in RAM' : (v.installed ? 'Installed' : 'Not Downloaded')}</span>
            </div>
            <div class="muted" style="font-size:0.78rem;margin-bottom:8px;">${esc(v.role)}<br/>File: <code>${esc(v.filename)}</code> (${v.size_mb} MB)</div>
            <div class="row">
              ${v.installed
                ? `<button type="button" class="btn-sm btn-cyan" onclick="warmLoadModel('kokoro','${esc(v.variant)}')">Warm Load</button>`
                : `<button type="button" class="btn-sm btn-gold" onclick="pullModel('kokoro','${esc(v.variant)}')">Pull Variant</button>`}
            </div>
          </div>
        `;
      }).join('');
    }

    const mmGrid = document.getElementById('models-magpie-grid');
    if (mmGrid) {
      mmGrid.innerHTML = `
        <div class="box">
          <span class="box-title">Runtime Binary &amp; Weights</span>
          <div>NeMo-Speech.cpp: <span class="badge ${mag.nemo_speech_bin ? 'badge-ok' : 'badge-warn'}">${mag.nemo_speech_bin ? 'Installed' : 'Missing'}</span></div>
          <div style="margin-top:4px;">Magpie 357M GGUF: <code>${esc(mag.magpie_model ? 'Cached' : 'Missing')}</code></div>
          <div>NanoCodec 22kHz GGUF: <code>${esc(mag.codec_model ? 'Cached' : 'Missing')}</code></div>
        </div>
        <div class="box">
          <span class="box-title">Capabilities</span>
          <div class="muted">Native CUDA C++ inference with zero Python overhead and automatic memory release. Speakers: Aria, Jason, John, Leo, Sofia across 10 languages.</div>
        </div>
      `;
    }

    const qBadge = document.getElementById('models-qwen-runtime-badge');
    if (qBadge) {
      qBadge.className = 'badge ' + (qwen.cuda_available ? 'badge-ok' : (qwen.ready ? 'badge-cyan' : 'badge-warn'));
      qBadge.textContent = qwen.ready ? `PyTorch ${qwen.torch_version || ''} · CUDA ${qwen.cuda_available ? 'Yes' : 'No'}` : 'Venv Not Installed';
    }
    const mqGrid = document.getElementById('models-qwen-grid');
    if (mqGrid) {
      mqGrid.innerHTML = Object.values(qDetails).map(m => {
        const loaded = qwenWarm && qwenAlias === m.alias;
        return `
          <div class="box" style="${loaded ? 'border-color:var(--ok);' : ''}">
            <div class="row-between" style="margin-bottom:6px;">
              <strong style="color:var(--gold-bright);">${esc(m.label)}</strong>
              <span class="badge ${loaded ? 'badge-ok' : (m.cached ? 'badge-cyan' : 'badge-warn')}">${loaded ? 'Loaded in VRAM' : (m.cached ? 'Cached (' + m.disk_gb + ' GB)' : 'Not Cached (~' + m.approx_disk_gb + ' GB)')}</span>
            </div>
            <div class="muted" style="font-size:0.78rem;margin-bottom:6px;">${esc(m.description)}</div>
            <div class="row" style="margin-bottom:8px;">
              <span class="badge">~${(m.estimated_vram_mb / 1024).toFixed(1)} GB VRAM</span>
              ${m.supports_instruct ? '<span class="badge badge-cyan">Style Instruct</span>' : ''}
              ${m.supports_design ? '<span class="badge badge-gold">Voice Design</span>' : ''}
              ${m.supports_cloning ? '<span class="badge badge-ok">Zero-Shot Cloning</span>' : ''}
            </div>
            <div class="row">
              ${m.cached
                ? (loaded
                    ? `<button type="button" class="btn-sm btn-danger" onclick="unloadQwenVram()">Unload GPU VRAM</button>`
                    : `<button type="button" class="btn-sm btn-cyan" onclick="warmLoadModel('qwen3','${esc(m.alias)}')">Warm Load VRAM</button>`)
                : `<button type="button" class="btn-sm btn-gold" onclick="pullModel('qwen3','${esc(m.alias)}')">Pull / Install Model</button>`}
            </div>
          </div>
        `;
      }).join('');
    }

    const instBadge = document.getElementById('models-instant-badge');
    const instInfo = document.getElementById('models-instant-info');
    if (instBadge) {
      instBadge.className = 'badge ' + (sysE.ready ? 'badge-ok' : 'badge-warn');
      instBadge.textContent = sysE.ready ? 'Ready' : 'Unavailable';
    }
    if (instInfo) {
      const osVoices = st.voices?.system?.installed_os_voices || [];
      instInfo.innerHTML = `Engine: <code>${esc(sysE.engine)}</code> &bull; Binary: <code>${esc(sysE.binary || 'N/A')}</code> &bull; Installed OS voices (${osVoices.length}): ${osVoices.map(v => `<code>${esc(v)}</code>`).join(', ')}`;
    }
  }

  /* ── Voices & Saved Profiles Browser + CRUD ───────────────────────── */
  function loadProfileIntoStudio(name) {
    const prof = STATE.studio?.voices?.saved_profiles?.[name];
    if (!prof) return;
    const mode = prof.profile || (prof.ref_audio ? 'clone' : (prof.voice_description ? 'design' : 'fast'));
    if (mode === 'magpie' || prof.engine === 'magpie') {
      selectModeTab('fast');
      selectFastEngine('magpie');
      STATE.selectedMagpieVoice = prof.voice || 'Aria';
      renderMagpieVoices();
    } else if (mode === 'instant' || prof.engine === 'system') {
      selectModeTab('fast');
      selectFastEngine('instant');
      const sel = document.getElementById('instant-voice-select');
      if (sel && prof.voice) sel.value = prof.voice;
    } else if (mode === 'quality') {
      selectModeTab('quality');
      STATE.selectedQwenSpeaker = prof.voice || 'Ryan';
      renderQwenSpeakers();
      setInstruct(prof.instruct || '');
    } else if (mode === 'design') {
      selectModeTab('design');
      setVoiceDesign(prof.voice_description || prof.instruct || '');
    } else if (mode === 'clone') {
      selectModeTab('clone');
      if (prof.ref_audio) {
        const fname = prof.ref_audio.split(/[\\/]/).pop();
        setActiveCloneClip({
          filename: fname,
          path: prof.ref_audio,
          url: '/api/v1/reference/' + encodeURIComponent(fname),
          duration_seconds: null
        });
      }
      const rtEl = document.getElementById('clone-ref-text');
      if (rtEl) rtEl.value = prof.ref_text || '';
    } else {
      selectModeTab('fast');
      selectFastEngine('kokoro');
      if ((prof.voice || '').includes('+')) {
        const chk = document.getElementById('kokoro-blend-toggle');
        if (chk) chk.checked = true;
        STATE.blendEnabled = true;
        document.getElementById('kokoro-blend-box')?.classList.remove('hidden');
        STATE.blendVoices = prof.voice.split('+').map(p => {
          const [v, w] = p.split(':');
          return { voice: v.trim(), weight: parseFloat(w || '1.0') || 1.0 };
        });
        renderBlendRows();
      } else {
        STATE.selectedKokoroVoice = prof.voice || 'af_heart';
        renderKokoroVoiceChips();
      }
    }
    const spd = document.getElementById('studio-speed');
    if (spd && prof.speed) { spd.value = String(prof.speed); syncSpeedSlider(); }
    const lang = document.getElementById('studio-language');
    if (lang && prof.language) {
      if (Array.from(lang.options).some(o => o.value === prof.language)) lang.value = prof.language;
    }
    const ch = document.getElementById('studio-chime');
    if (ch) ch.value = prof.chime || '';
    switchWorkspace('studio');
    showToast(`Loaded profile "${name}" into Studio.`);
  }

  function renderLeftProfiles() {
    const listEl = document.getElementById('left-profiles-list');
    const gridEl = document.getElementById('voices-profiles-grid');
    const profiles = Object.values(STATE.studio?.voices?.saved_profiles || {});
    const q = (document.getElementById('left-profile-filter')?.value || '').trim().toLowerCase();
    const filtered = profiles.filter(p => !q || [p.name, p.engine, p.profile, p.voice, p.notes].some(v => String(v || '').toLowerCase().includes(q)));

    if (listEl) {
      listEl.innerHTML = filtered.map(p => `
        <div class="profile-item">
          <div class="row-between">
            <strong style="font-size:0.80rem;color:var(--gold-bright);">${esc(p.name)}</strong>
            <span class="badge ${p.profile === 'clone' ? 'badge-ok' : (p.profile === 'design' ? 'badge-gold' : 'badge-cyan')}">${esc(p.profile)}</span>
          </div>
          <div class="muted" style="font-size:0.71rem;">${esc(p.engine)} &bull; ${esc(p.ref_audio ? p.ref_audio.split(/[\\/]/).pop() : (p.voice_description ? 'VoiceDesign' : p.voice))}</div>
          <div class="row">
            <button type="button" class="btn-sm btn-gold" onclick="loadProfileIntoStudio('${esc(p.name)}')">Use</button>
            <button type="button" class="btn-sm btn-cyan" onclick="runBrowserAudition({voice_profile:'${esc(p.name)}',text:'Testing saved voice profile ${esc(p.name)}.',allow_fallback:true})">&#9654;</button>
            ${!p.builtin ? `<button type="button" class="btn-sm" onclick="openProfileModal('${esc(p.name)}')">Edit</button><button type="button" class="btn-sm btn-danger" onclick="confirmDeleteProfile('${esc(p.name)}')">&times;</button>` : ''}
          </div>
        </div>
      `).join('') || '<div class="muted" style="font-size:0.78rem;">No matching profiles.</div>';
    }

    if (gridEl) {
      gridEl.innerHTML = profiles.map(p => `
        <div class="box">
          <div class="row-between" style="margin-bottom:4px;">
            <strong style="color:var(--gold-bright);">${esc(p.name)}</strong>
            <span class="badge ${p.builtin ? '' : 'badge-gold'}">${p.builtin ? 'Built-in' : 'Custom'} · ${esc(p.profile)}</span>
          </div>
          <div class="muted" style="font-size:0.77rem;margin-bottom:6px;">
            Engine: <code>${esc(p.engine)}</code> &bull; Voice: <code>${esc(p.voice)}</code><br/>
            ${p.notes ? esc(p.notes) : (p.voice_description ? esc(p.voice_description.slice(0, 90)) : (p.ref_audio ? 'Clone Ref: ' + esc(p.ref_audio.split(/[\\/]/).pop()) : ''))}
          </div>
          <div class="row">
            <button type="button" class="btn-sm btn-gold" onclick="loadProfileIntoStudio('${esc(p.name)}')">Use in Studio</button>
            <button type="button" class="btn-sm btn-cyan" onclick="runBrowserAudition({voice_profile:'${esc(p.name)}',text:'Testing saved voice profile ${esc(p.name)}.',allow_fallback:true})">Audition</button>
            ${!p.builtin ? `<button type="button" class="btn-sm" onclick="openProfileModal('${esc(p.name)}')">Edit</button><button type="button" class="btn-sm btn-danger" onclick="confirmDeleteProfile('${esc(p.name)}')">Delete</button>` : ''}
          </div>
        </div>
      `).join('');
    }
  }

  function renderVoicesBrowser() {
    const body = document.getElementById('voices-directory-body');
    if (!body || !STATE.studio) return;
    const q = (document.getElementById('voices-dir-search')?.value || '').trim().toLowerCase();
    const kokMap = STATE.studio.voices?.kokoro?.voices_by_language || {};
    const magList = (STATE.studio.voices?.magpie?.speakers || []).filter(s => !q || s.name.toLowerCase().includes(q) || s.style.toLowerCase().includes(q));
    const qwenList = (STATE.studio.voices?.qwen3?.custom_speakers || []).filter(s => !q || s.name.toLowerCase().includes(q) || s.style.toLowerCase().includes(q) || s.language.toLowerCase().includes(q));

    let html = '';
    if (qwenList.length) {
      html += `<div class="box"><span class="box-title">Qwen3-TTS Studio Speakers (${qwenList.length})</span><div class="grid-3">` +
        qwenList.map(s => `
          <div class="profile-item">
            <div class="row-between"><strong>${esc(s.name)}</strong><span class="badge badge-cyan">${esc(s.language)}</span></div>
            <div class="muted" style="font-size:0.73rem;">${esc(s.style)}</div>
            <div class="row">
              <button type="button" class="btn-sm btn-gold" onclick="STATE.selectedQwenSpeaker='${esc(s.name)}';selectModeTab('quality');renderQwenSpeakers();switchWorkspace('studio')">Use</button>
              <button type="button" class="btn-sm btn-cyan" onclick="auditionVoice('quality','${esc(s.name)}','English')">Audition</button>
            </div>
          </div>
        `).join('') + `</div></div>`;
    }
    if (magList.length) {
      html += `<div class="box"><span class="box-title">NVIDIA Magpie 357M Speakers (${magList.length})</span><div class="grid-3">` +
        magList.map(s => `
          <div class="profile-item">
            <div class="row-between"><strong>${esc(s.name)}</strong><span class="badge badge-cyan">CUDA C++</span></div>
            <div class="muted" style="font-size:0.73rem;">${esc(s.style)}</div>
            <div class="row">
              <button type="button" class="btn-sm btn-gold" onclick="STATE.selectedMagpieVoice='${esc(s.name)}';selectModeTab('fast');selectFastEngine('magpie');renderMagpieVoices();switchWorkspace('studio')">Use</button>
              <button type="button" class="btn-sm btn-cyan" onclick="auditionVoice('magpie','${esc(s.name)}','en-US')">Audition</button>
            </div>
          </div>
        `).join('') + `</div></div>`;
    }

    const kokHtml = Object.entries(kokMap).map(([lang, list]) => {
      const hits = list.filter(v => !q || v.toLowerCase().includes(q) || lang.toLowerCase().includes(q));
      if (!hits.length) return '';
      return `
        <div class="box">
          <span class="box-title">Kokoro-82M &bull; ${esc(lang)} (${hits.length})</span>
          <div class="voice-chip-grid" style="max-height:none;">
            ${hits.map(v => `
              <div class="voice-chip">
                <strong>${esc(v)}</strong>
                <div class="row">
                  <button type="button" class="btn-sm" onclick="addVoiceToBlend('${esc(v)}')" title="Add to Kokoro blend">+Blend</button>
                  <button type="button" class="btn-sm btn-gold" onclick="STATE.selectedKokoroVoice='${esc(v)}';selectModeTab('fast');selectFastEngine('kokoro');renderKokoroVoiceChips();switchWorkspace('studio')">Use</button>
                  <button type="button" class="btn-sm btn-cyan" onclick="auditionVoice('fast','${esc(v)}','${esc(lang)}')">&#9654;</button>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      `;
    }).join('');
    body.innerHTML = html + kokHtml;
  }

  function syncProfileModalMode() {
    const mode = document.getElementById('pf-profile')?.value || 'fast';
    document.getElementById('pf-instruct-wrap')?.classList.toggle('hidden', mode !== 'quality');
    document.getElementById('pf-design-wrap')?.classList.toggle('hidden', mode !== 'design');
    document.getElementById('pf-clone-wrap')?.classList.toggle('hidden', mode !== 'clone');
  }

  function openProfileModal(editName = '') {
    const dlg = document.getElementById('dlg-profile');
    if (!dlg) return;
    const p = editName ? STATE.studio?.voices?.saved_profiles?.[editName] : null;
    document.getElementById('dlg-profile-title').textContent = p ? `Edit Voice Profile: ${p.name}` : 'Save Named Voice Profile';
    document.getElementById('pf-name').value = p?.name || '';
    document.getElementById('pf-profile').value = p?.profile || 'fast';
    document.getElementById('pf-voice').value = p?.voice || 'af_heart';
    document.getElementById('pf-language').value = p?.language || 'en-us';
    document.getElementById('pf-speed').value = String(p?.speed ?? 1.0);
    document.getElementById('pf-chime').value = p?.chime || '';
    document.getElementById('pf-instruct').value = p?.instruct || '';
    document.getElementById('pf-design-desc').value = p?.voice_description || '';
    document.getElementById('pf-ref-audio').value = p?.ref_audio || '';
    document.getElementById('pf-ref-text').value = p?.ref_text || '';
    document.getElementById('pf-notes').value = p?.notes || '';
    syncProfileModalMode();
    dlg.showModal();
  }

  function openProfileFromStudio(forceMode = null) {
    const payload = buildStudioPayload();
    const mode = forceMode || payload.profile || 'fast';
    openProfileModal('');
    document.getElementById('pf-profile').value = mode;
    document.getElementById('pf-voice').value = payload.voice || (mode === 'clone' ? 'clone' : (mode === 'design' ? 'design' : 'af_heart'));
    document.getElementById('pf-language').value = payload.language || (mode === 'fast' ? 'en-us' : 'English');
    document.getElementById('pf-speed').value = String(payload.speed || 1.0);
    document.getElementById('pf-chime').value = payload.chime || '';
    document.getElementById('pf-instruct').value = payload.instruct || '';
    document.getElementById('pf-design-desc').value = payload.voice_description || '';
    document.getElementById('pf-ref-audio').value = payload.ref_audio || '';
    document.getElementById('pf-ref-text').value = payload.ref_text || '';
    syncProfileModalMode();
  }

  async function submitProfileForm(e) {
    e.preventDefault();
    const prof = document.getElementById('pf-profile').value;
    const engineMap = { fast: 'kokoro', magpie: 'magpie', quality: 'qwen3', design: 'qwen3', clone: 'qwen3', instant: 'system' };
    const body = {
      action: 'save',
      name: document.getElementById('pf-name').value.trim(),
      engine: engineMap[prof] || 'kokoro',
      profile: prof,
      voice: document.getElementById('pf-voice').value.trim() || 'af_heart',
      language: document.getElementById('pf-language').value.trim() || 'en-us',
      speed: parseFloat(document.getElementById('pf-speed').value || '1.0') || 1.0,
      chime: document.getElementById('pf-chime').value.trim(),
      instruct: document.getElementById('pf-instruct').value.trim(),
      voice_description: document.getElementById('pf-design-desc').value.trim(),
      ref_audio: document.getElementById('pf-ref-audio').value.trim(),
      ref_text: document.getElementById('pf-ref-text').value.trim(),
      notes: document.getElementById('pf-notes').value.trim()
    };
    try {
      const res = await api('/api/v1/profiles', 'POST', body);
      if (STATE.studio?.voices) STATE.studio.voices.saved_profiles = res.profiles;
      renderLeftProfiles();
      document.getElementById('dlg-profile')?.close();
      showToast(`Saved voice profile "${body.name}".`);
    } catch (err) {
      showToast('Save profile error: ' + err.message, true);
    }
  }

  function confirmDeleteProfile(name) {
    openConfirmDialog(`Delete custom voice profile "${name}"?`, async () => {
      const res = await api('/api/v1/profiles', 'POST', { action: 'delete', name });
      if (STATE.studio?.voices) STATE.studio.voices.saved_profiles = res.profiles;
      renderLeftProfiles();
      showToast(`Deleted profile "${name}".`);
    });
  }

  function openConfirmDialog(msg, onConfirm) {
    const dlg = document.getElementById('dlg-confirm');
    const p = document.getElementById('dlg-confirm-msg');
    const ok = document.getElementById('dlg-confirm-ok');
    if (!dlg || !p || !ok) return;
    p.textContent = msg;
    ok.onclick = async () => {
      dlg.close();
      try { await onConfirm(); } catch (e) { showToast(e.message, true); }
    };
    dlg.showModal();
  }

  /* ── Hosting, Status & Settings ───────────────────────────────────── */
  function renderVoiceStatus() {
    const st = STATE.status;
    if (!st) return;
    const cfg = st.settings || {};
    const pb = st.playback || {};
    const mb = document.getElementById('voice-mute-badge');
    if (mb) {
      if (cfg.muted) { mb.className = 'badge badge-danger'; mb.textContent = 'Muted'; }
      else if (st.in_quiet_hours_now) { mb.className = 'badge badge-gold'; mb.textContent = 'Quiet Hours'; }
      else { mb.className = 'badge badge-ok'; mb.textContent = pb.playing ? 'Speaking' : 'Ready'; }
    }
    const vd = document.getElementById('voice-defaults');
    if (vd) {
      vd.innerHTML = `
        Profile: <code>${esc(cfg.default_profile)}</code><br/>
        Kokoro voice: <code>${esc(cfg.default_voice)}</code> (speed ${esc(cfg.default_speed)})<br/>
        Qwen3 quality voice: <code>${esc(cfg.default_quality_voice)}</code> (${esc(cfg.default_quality_model)})<br/>
        Quiet hours: <code>${esc(cfg.quiet_hours || 'disabled')}</code>
      `;
    }
    const ve = document.getElementById('voice-engines');
    if (ve) {
      ve.innerHTML = `
        Uptime: <code>${esc(st.uptime_seconds)}s</code><br/>
        Playing: <code>${pb.playing ? 'yes' : 'no'}</code> &bull; Queued: <code>${esc(pb.queued_items ?? 0)}</code><br/>
        Saved voice profiles: <code>${esc(st.profile_count ?? 0)}</code><br/>
        Inbox dir: <code>${esc(st.watch_dir || '')}</code>
      `;
    }
    const muteBtn = document.getElementById('btn-mute-toggle');
    if (muteBtn) muteBtn.textContent = cfg.muted ? 'Unmute Host Speakers' : 'Mute Host Speakers';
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

    if (card) card.classList.toggle('intranet-on', isLan);
    const label = isLan ? 'INTRANET (LAN)' : 'LOCAL ONLY';
    const cls = isLan ? 'badge badge-cyan' : 'badge badge-ok';
    if (badge) { badge.className = cls; badge.textContent = label; }
    if (headerBadge) { headerBadge.className = cls; headerBadge.textContent = label; }
    if (authBadge) {
      authBadge.className = h.auth_required ? 'badge badge-gold' : 'badge';
      authBadge.textContent = h.auth_required
        ? `Bearer Auth Required${h.token_preview ? ' · ' + h.token_preview : ''}`
        : (h.token_configured ? `Token Ready (${h.token_preview})` : 'Local Loopback Only');
    }
    if (smBadge) {
      smBadge.className = h.server_manager_synced ? 'badge badge-ok' : 'badge';
      smBadge.textContent = h.server_manager_synced ? 'Server Manager: Synced' : 'Server Manager: Standalone';
    }
    if (toggleBtn) {
      toggleBtn.textContent = isLan ? 'Switch to Local Only' : 'Enable Intranet (LAN)';
      toggleBtn.className = isLan ? 'btn-danger' : 'btn-gold';
    }
    const ci = h.connect_instructions || {};
    const sumEl = document.getElementById('hosting-summary');
    if (sumEl) sumEl.textContent = ci.summary || '';
    const urls = isLan && (h.intranet_urls || []).length ? h.intranet_urls : [h.canonical_url || 'https://roshi.speech.local/'];
    const urlsEl = document.getElementById('hosting-urls');
    if (urlsEl) urlsEl.innerHTML = urls.map(u => `<a href="${esc(u)}" target="_blank">${esc(u)}</a>`).join('');
    const tokInfo = document.getElementById('hosting-token-info');
    if (tokInfo) {
      tokInfo.innerHTML = h.token_configured
        ? `Token preview: <code>${esc(h.token_preview)}</code><br/><span class="muted">Header: <code>${esc(ci.auth_header || 'Authorization: Bearer <YOUR_BEARER_TOKEN>')}</code></span>`
        : 'No LAN token generated yet. Enabling Intranet (LAN) auto-generates a secure <code>rsh_...</code> Bearer token.';
    }
    const connCmd = document.getElementById('hosting-connect-cmd');
    if (connCmd) connCmd.textContent = ci.curl_example || '';
    const oaiCmd = document.getElementById('openai-tts-cmd');
    if (oaiCmd) oaiCmd.textContent = ci.openai_tts_example || '';
  }

  async function toggleHostingMode() {
    const isLan = Boolean(STATE.hosting && STATE.hosting.intranet_enabled);
    const action = isLan ? 'disable_intranet' : 'enable_intranet';
    try {
      STATE.hosting = await api('/api/v1/hosting', 'POST', { action, require_auth: true });
      document.getElementById('hosting-token-revealed')?.classList.add('hidden');
      renderHosting();
      showToast(STATE.hosting.intranet_enabled ? 'Intranet (LAN) access enabled with Bearer auth.' : 'Switched back to Local-Only mode.');
    } catch (e) {
      showToast('Hosting update error: ' + e.message, true);
    }
  }

  async function rotateHostingToken() {
    try {
      STATE.hosting = await api('/api/v1/hosting', 'POST', { action: 'rotate_token' });
      document.getElementById('hosting-token-revealed')?.classList.add('hidden');
      renderHosting();
      showToast('Rotated LAN Bearer token (' + (STATE.hosting.token_preview || 'updated') + ').');
    } catch (e) {
      showToast('Rotate token error: ' + e.message, true);
    }
  }

  async function revealHostingToken() {
    try {
      const res = await api('/api/v1/hosting', 'POST', { action: 'reveal_token' });
      const el = document.getElementById('hosting-token-revealed');
      if (el) {
        el.innerHTML = res.bearer_token
          ? `<code style="color:var(--gold-bright);word-break:break-all;">Bearer ${esc(res.bearer_token)}</code>`
          : '<span class="muted">No token generated yet — enable Intranet or click Rotate Token.</span>';
        el.classList.remove('hidden');
      }
    } catch (e) {
      showToast('Reveal token blocked: ' + e.message, true);
    }
  }

  async function testChime() {
    try {
      await api('/chime', 'POST', { chime: 'ping' });
      showToast('Played ping chime on host speakers.');
    } catch (e) {
      showToast('Chime error: ' + e.message, true);
    }
  }

  async function toggleHostMute() {
    const muted = Boolean(STATE.status?.settings?.muted);
    try {
      await api('/api/v1/settings', 'POST', { muted: !muted });
      await loadAll();
      showToast(!muted ? 'Host speakers muted.' : 'Host speakers unmuted.');
    } catch (e) {
      showToast('Settings error: ' + e.message, true);
    }
  }

  async function saveCurrentDefaults() {
    const p = buildStudioPayload();
    const updates = {
      default_profile: p.profile,
      default_speed: p.speed,
      clean_markdown: p.clean_markdown
    };
    if (p.profile === 'fast' && p.voice) updates.default_voice = p.voice;
    if (p.profile === 'magpie' && p.voice) updates.default_magpie_voice = p.voice;
    if (p.profile === 'quality' && p.voice) updates.default_quality_voice = p.voice;
    if (p.quality_model) updates.default_quality_model = p.quality_model;
    try {
      await api('/api/v1/settings', 'POST', updates);
      await loadAll();
      showToast('Saved current Studio voice settings as default.');
    } catch (e) {
      showToast('Settings error: ' + e.message, true);
    }
  }

  /* ── Data Hydration ───────────────────────────────────────────────── */
  function populateStaticStudioSelectors() {
    const st = STATE.studio;
    if (!st) return;

    const langFilter = document.getElementById('kokoro-lang-filter');
    if (langFilter) {
      const cur = langFilter.value || 'all';
      const langs = st.languages?.kokoro || [];
      langFilter.innerHTML = '<option value="all">All Languages (' + langs.length + ')</option>' +
        langs.map(l => `<option value="${esc(l)}">${esc(l)}</option>`).join('');
      if (langs.includes(cur)) langFilter.value = cur;
    }

    const instSel = document.getElementById('instant-voice-select');
    if (instSel) {
      const osv = st.voices?.system?.installed_os_voices || ['default'];
      instSel.innerHTML = osv.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
    }

    const chSel = document.getElementById('studio-chime');
    if (chSel) {
      const cur = chSel.value;
      const chimes = st.chimes || [];
      chSel.innerHTML = '<option value="">None</option>' +
        chimes.map(c => `<option value="${esc(c.name)}">${esc(c.name)} — ${esc(c.description.slice(0, 42))}</option>`).join('');
      chSel.value = cur;
    }

    const devSel = document.getElementById('studio-device');
    if (devSel) {
      const cur = devSel.value;
      const devs = st.audio_output?.devices || [];
      devSel.innerHTML = '<option value="">Default System Output</option>' +
        devs.map(d => `<option value="${esc(d.index)}">${esc(d.name)} (${esc(d.hostapi)})${d.is_default ? ' [Default]' : ''}</option>`).join('');
      devSel.value = cur;
    }

    const cfg = st.settings || {};
    const mdChk = document.getElementById('studio-clean-md');
    if (mdChk && mdChk.dataset.init !== '1') {
      mdChk.checked = Boolean(cfg.clean_markdown);
      mdChk.dataset.init = '1';
    }
    const spd = document.getElementById('studio-speed');
    if (spd && spd.dataset.init !== '1' && cfg.default_speed) {
      spd.value = String(cfg.default_speed);
      spd.dataset.init = '1';
    }
    populateLanguageSelect();
  }

  async function refreshGeneratedHistory() {
    try {
      const res = await api('/api/v1/generated');
      STATE.generated = res.items || [];
      renderHistoryList();
    } catch {}
  }

  async function refreshReferenceClips() {
    try {
      const res = await api('/api/v1/reference');
      STATE.referenceClips = res.items || [];
      const sel = document.getElementById('clone-saved-select');
      if (sel) {
        const cur = sel.value;
        sel.innerHTML = '<option value="">-- Or select saved clip (' + STATE.referenceClips.length + ') --</option>' +
          STATE.referenceClips.map(c => `<option value="${esc(c.filename)}">${esc(c.filename)}${c.duration_seconds != null ? ' (' + c.duration_seconds + 's)' : ''}</option>`).join('');
        sel.value = cur;
      }
    } catch {}
  }

  async function refreshModelsOnly() {
    const st = await api('/api/v1/studio/state');
    STATE.studio = st;
    renderModelsEverywhere();
    updateCloneBannerStatus();
  }

  async function loadAll() {
    try {
      const [studio, status, hosting, gen, refs] = await Promise.all([
        api('/api/v1/studio/state'),
        api('/api/v1/status'),
        api('/api/v1/hosting'),
        api('/api/v1/generated'),
        api('/api/v1/reference')
      ]);
      STATE.studio = studio;
      STATE.status = status;
      STATE.hosting = hosting;
      STATE.generated = gen.items || [];
      STATE.referenceClips = refs.items || [];

      populateStaticStudioSelectors();
      renderModelsEverywhere();
      renderLeftProfiles();
      renderKokoroVoiceChips();
      renderMagpieVoices();
      renderQwenSpeakers();
      renderVoicesBrowser();
      renderVoiceStatus();
      renderHosting();
      renderHistoryList();
      updateCloneBannerStatus();
      syncSpeedSlider();
      const sel = document.getElementById('clone-saved-select');
      if (sel) {
        sel.innerHTML = '<option value="">-- Or select saved clip (' + STATE.referenceClips.length + ') --</option>' +
          STATE.referenceClips.map(c => `<option value="${esc(c.filename)}">${esc(c.filename)}${c.duration_seconds != null ? ' (' + c.duration_seconds + 's)' : ''}</option>`).join('');
      }
      if (!STATE.outputTrack && STATE.generated.length) {
        loadOutputTrack(STATE.generated[0], false);
      }
    } catch (e) {
      showToast('Load error: ' + e.message, true);
    }
  }

  initResizers();
  initCloneDropzone();
  syncLayoutUI();
  syncSpeedSlider();
  window.addEventListener('DOMContentLoaded', () => {
    const pill = document.getElementById('roshiAppInstallPill');
    const slot = document.getElementById('topbar-install-slot');
    if (pill && slot) slot.appendChild(pill);
  });
  (function restoreSavedView() {
    try {
      const saved = localStorage.getItem(LAYOUT_KEYS.view);
      if (saved && ['studio', 'models', 'voices', 'hosting'].includes(saved)) switchWorkspace(saved);
    } catch {}
  })();
  function syncStudioDocumentLocale() {
    try {
      const sp = new URLSearchParams(window.location.search).get('lang');
      const raw = sp || (navigator.languages && navigator.languages[0]) || navigator.language || 'en';
      const loc = (typeof Intl !== 'undefined' && Intl.Locale) ? new Intl.Locale(raw) : null;
      const base = loc ? loc.language : String(raw).split('-')[0].toLowerCase();
      document.documentElement.lang = sp ? raw : (base || 'en');
      document.documentElement.dir = ['ar', 'he', 'fa', 'ur'].includes(base) ? 'rtl' : 'ltr';
    } catch (_) {}
  }

  syncStudioDocumentLocale();
  loadAll();
"""


def build_speech_dashboard_html() -> str:
    """Assemble the complete Speech Generation Studio HTML document."""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#08101c" />
  <title>Roshi's Speech MCP — Speech Generation Studio &amp; Hosting Dashboard</title>
  <link rel="icon" type="image/png" href="/assets/logo.png" />
  <link rel="manifest" href="/manifest.webmanifest" />
  <style>{_STUDIO_CSS}</style>
</head>
<body>
{_STUDIO_HTML_BODY}
  <script>{_STUDIO_JS}</script>
{render_app_install_widget(APP_NAME, APP_CANONICAL_URL)}
</body>
</html>
"""


SPEECH_DASHBOARD_HTML = build_speech_dashboard_html()
