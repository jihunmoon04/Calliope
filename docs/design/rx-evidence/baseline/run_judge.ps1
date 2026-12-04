param([string[]]$Parts)
# One headless Claude Code session (claude-opus-5-5, subscription) per part, in the part's directory.
$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$sessions = Join-Path $base "sessions"
New-Item -ItemType Directory -Force $sessions | Out-Null
if ($env:ANTHROPIC_API_KEY) { throw "ANTHROPIC_API_KEY is set: the judge would bill the API. Unset it first." }
$jobs = foreach ($p in $Parts) {
  $dir = Join-Path $base "judging\$p"
  $log = Join-Path $sessions "$p.jsonl"
  Start-Job -ArgumentList $dir, $log -ScriptBlock {
    param($dir, $log)
    Set-Location $dir
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
    $prompt = "Read judge_v2_nocite.md in this directory and do exactly what it says: judge every item of bundle.json and write judging.json here, valid against judge_v2_nocite.schema.json."
    claude -p $prompt --model claude-opus-5-5 --output-format stream-json --verbose `
      --allowedTools "Read" "Write" "Edit" "Glob" "Grep" "Bash(uv run:*)" | Out-File -Encoding utf8 $log
    "$dir exit $LASTEXITCODE"
  }
}
$jobs | Wait-Job | Receive-Job
