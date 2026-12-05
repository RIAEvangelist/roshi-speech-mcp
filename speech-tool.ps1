<#
.SYNOPSIS
  Convenience wrapper for Roshi's Speech MCP CLI using the cached plugin venv.
.EXAMPLE
  .\speech-tool.ps1 speak "Build finished!"
  .\speech-tool.ps1 notify attention "Antigravity needs your input"
  .\speech-tool.ps1 generate "Full narration" --profile quality --out C:\Users\codex\RoshiSpeech\briefing.wav --play
  .\speech-tool.ps1 daemon-start
#>
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$VenvPy = Join-Path $env:USERPROFILE ".cache\roshi-speech-mcp\venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    $VenvPy = (Get-Command python -ErrorAction Stop).Source
}
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$Root;$env:PYTHONPATH" } else { $Root }
& $VenvPy -m speech_mcp.cli @args
exit $LASTEXITCODE
