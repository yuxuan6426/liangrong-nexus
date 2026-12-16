<#
.SYNOPSIS
  一键重建量融智枢 (Q-Fintelligence) Python 3.11 虚拟环境并执行 8 道零 Token 实验复现门禁。
.EXAMPLE
  .\scripts\rebuild-venv.ps1
  .\scripts\rebuild-venv.ps1 -PythonExe "C:\ProgramData\miniconda3\python.exe" -SkipVerify
#>
param(
  [string]$PythonExe = "",
  [switch]$SkipVerify
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $PythonExe) {
  $candidates = @(
    "C:\ProgramData\miniconda3\python.exe",
    (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue)
  ) | Where-Object { $_ -and (Test-Path $_) -and ($_ -notmatch "WindowsApps\\python\.exe$") }
  $PythonExe = $candidates | Select-Object -First 1
}

if (-not $PythonExe) {
  throw "未检测到可用的 Python 3.11 解释器，请通过 -PythonExe 指定路径（避免 WindowsApps 占位符）。"
}

Write-Host "[1/4] 使用 Python 创建 .venv: $PythonExe" -ForegroundColor Cyan
& $PythonExe -m venv "$Root\.venv"

$VenvPy = "$Root\.venv\Scripts\python.exe"
$VenvPip = "$Root\.venv\Scripts\pip.exe"

Write-Host "[2/4] 安装锁定依赖 (requirements-lock.txt)..." -ForegroundColor Cyan
& $VenvPy -m pip install --upgrade pip
& $VenvPip install -r "$Root\requirements-lock.txt"

Write-Host "[3/4] 安装本地算法引擎 (engine/qf_algorithm) 与 Windows 兼容补丁..." -ForegroundColor Cyan
& $VenvPip install --no-deps -e "$Root\engine\qf_algorithm"
Copy-Item "$Root\engine\qf_algorithm\qf_algorithm\_windows_compat.py" "$Root\.venv\Lib\site-packages\sitecustomize.py" -Force

if (-not $SkipVerify) {
  Write-Host "[4/4] 运行零 Token 8 道实验复现门禁与 Skills 回归测试..." -ForegroundColor Cyan
  & "$Root\scripts\reproduce-all.ps1"
  & $VenvPy -m pytest "$Root\tests\test_skills_suite.py" -v
} else {
  Write-Host "[4/4] 已跳过复现验证 (-SkipVerify)。" -ForegroundColor Yellow
}

Write-Host "Python 环境重建完成。" -ForegroundColor Green
