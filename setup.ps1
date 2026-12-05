<#
.SYNOPSIS
  Zero-friction setup helper for Roshi's Speech MCP Antigravity Plugin, CLI & Local Trigger Daemon (Windows).
.PARAMETER InstallPlugin
  Copy this plugin into ~/.gemini/config/plugins/roshi-speech-mcp for Antigravity auto-discovery.
.PARAMETER SkipFastModels
  Skip downloading Kokoro-82M fast ONNX weights (~350 MB).
.PARAMETER InstallQuality
  Also create the isolated CUDA GPU venv and install Qwen3-TTS (high-quality expressive TTS, Voice Design, cloning).
.PARAMETER PreloadQwenModel
  Optional Qwen3 model alias to pre-download when -InstallQuality is used (e.g. 1.7b-custom or 0.6b-custom).
.PARAMETER StartDaemon
  Start the persistent local HTTP/OpenAI/drop-folder trigger daemon after setup.
#>
param(
    [switch]$InstallPlugin,
    [switch]$SkipFastModels,
    [switch]$InstallQuality,
    [string]$PreloadQwenModel = "",
    [switch]$StartDaemon
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot

Write-Host "==> Checking Python..." -ForegroundColor Cyan
$py = Get-Command python -ErrorAction Stop
Write-Host "    Found: $($py.Source)"

if ($InstallPlugin) {
    $Target = Join-Path $env:USERPROFILE ".gemini\config\plugins\roshi-speech-mcp"
    Write-Host "==> Installing Roshi's Speech MCP plugin to $Target ..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $Target | Out-Null
    $Items = @(
        "plugin.json",
        "mcp_config.json",
        "hooks.json",
        "pyproject.toml",
        "README.md",
        "LICENSE",
        "bootstrap_mcp.py",
        "run_mcp.py",
        "run_hook.py",
        "setup.ps1",
        "setup.sh",
        "speech-tool.ps1",
        "assets",
        "rules",
        "skills",
        "speech_mcp"
    )
    foreach ($item in $Items) {
        $src = Join-Path $RepoRoot $item
        $dst = Join-Path $Target $item
        if (Test-Path $src) {
            if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
            Copy-Item -Recurse -Force $src $dst
        }
    }
    Get-ChildItem -Path $Target -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "    Plugin installed!" -ForegroundColor Green
}

Write-Host "==> Pre-warming Python environment (mcp, kokoro-onnx, sounddevice, soundfile, imageio-ffmpeg)..." -ForegroundColor Cyan
$VenvDir = Join-Path $env:USERPROFILE ".cache\roshi-speech-mcp\venv"
if (-not (Test-Path (Join-Path $VenvDir "Scripts\python.exe"))) {
    python -m venv $VenvDir
}
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
& $VenvPy -m pip install --quiet --upgrade pip
& $VenvPy -m pip install --quiet "mcp>=2.0.0" "kokoro-onnx>=0.4.9" "sounddevice>=0.5.0" "soundfile>=0.12.0" "imageio-ffmpeg>=0.5.1" "numpy>=2.0.0"
"ok" | Set-Content -Path (Join-Path $VenvDir ".deps_ready_v1") -Encoding ASCII
Write-Host "    Core Python environment ready at $VenvDir" -ForegroundColor Green

$env:PYTHONPATH = $RepoRoot

if (-not $SkipFastModels) {
    Write-Host "==> Downloading fast Kokoro-82M ONNX weights + 50-voice pack (~350 MB)..." -ForegroundColor Cyan
    & $VenvPy -m speech_mcp.cli setup --profile fast | Out-Null
    Write-Host "    Fast engine (Kokoro-82M) ready!" -ForegroundColor Green
}

if ($InstallQuality) {
    Write-Host "==> Setting up isolated GPU venv for high-quality Qwen3-TTS..." -ForegroundColor Cyan
    $qArgs = @("-m", "speech_mcp.cli", "setup", "--profile", "quality")
    if ($PreloadQwenModel) {
        $qArgs += @("--preload-qwen", $PreloadQwenModel)
    }
    & $VenvPy @qArgs
    Write-Host "    High-quality engine (Qwen3-TTS) setup complete!" -ForegroundColor Green
}

if ($StartDaemon) {
    Write-Host "==> Starting local speech trigger daemon (https://roshi.speech.local)..." -ForegroundColor Cyan
    & $VenvPy -m speech_mcp.cli daemon-start
}

Write-Host ""
Write-Host "All set! Next steps:" -ForegroundColor Green
Write-Host "  - Speak aloud:    .\speech-tool.ps1 speak `"Hello Roshi, local speech is online.`""
Write-Host "  - Attention cue:  .\speech-tool.ps1 notify attention `"I need your input.`""
Write-Host "  - Check runtime:  .\speech-tool.ps1 doctor --profile all"
