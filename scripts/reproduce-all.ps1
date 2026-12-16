$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
}
$env:PYTHONUTF8 = "1"
$env:QF_DATA_ROOT = Join-Path $RepoRoot "dataset"
& $PyExe -B (Join-Path $RepoRoot "scripts\reproduce_all.py") @args
