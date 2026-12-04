# Starts the Calliope web app and opens it in the browser (UX-1). Run by start-calliope.cmd at the
# repository root; extra arguments go to `python -m tools.serve` (for example `--port 8766`).
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $found = Get-Command python -ErrorAction SilentlyContinue
    if (-not $found) {
        Write-Host "Python 3.12 not found: create .venv (python -m venv .venv) and install with pip install -e "".[agent]""."
        exit 2
    }
    $python = $found.Source
}

$env:PYTHONPATH = "$root"
$env:PYTHONIOENCODING = "utf-8"
$serveArgs = @("-m", "tools.serve", "--open")
$envFile = Join-Path $root ".env"
if (Test-Path $envFile) { $serveArgs += @("--env-file", $envFile) }
$serveArgs += $args

Write-Host "Calliope: starting (close this window or press Ctrl+C to stop)"
& $python @serveArgs
exit $LASTEXITCODE
