<#
.SYNOPSIS
  量融智枢 (Q-Fintelligence) 一键 Web 版启动器（零安装包门槛，与桌面安装版共享完全一致的工作区与技能能力）
.DESCRIPTION
  默认模式：在本机启动 http://127.0.0.1:8799 并免配对直开浏览器。
  局域网模式 (-Lan)：允许同 Wi-Fi 下队友/评委通过局域网地址配对访问。
  公网反代模式 (-PublicUrl https://...)：对接宝塔 / Nginx / Caddy / cloudflared 秒变在线 Web 版。
.EXAMPLE
  .\scripts\start-qf-web.ps1
  .\scripts\start-qf-web.ps1 -Lan
  .\scripts\start-qf-web.ps1 -PublicUrl "https://qf.example.com"
  .\scripts\start-qf-web.ps1 -Status
  .\scripts\start-qf-web.ps1 -Stop
#>
param(
    [switch]$Lan,
    [string]$PublicUrl = "",
    [int]$Port = 8799,
    [switch]$NoOpen,
    [switch]$Status,
    [switch]$Stop
)

$ErrorActionPreference = "Stop"
$WorkspaceRoot = Split-Path -Parent $PSScriptRoot
$AppDir = Join-Path $WorkspaceRoot "app"
$DataDir = Join-Path $WorkspaceRoot ".runtime\qf-bot-data"
$PidFile = Join-Path $WorkspaceRoot ".runtime\qf-web-server.pid"
$EnvFile = Join-Path $WorkspaceRoot ".env"
$BaseUrl = "http://127.0.0.1:$Port"

New-Item -ItemType Directory -Force -Path (Join-Path $WorkspaceRoot ".runtime") | Out-Null

# 静默加载根目录 .env（严禁回显密钥值）
if (Test-Path $EnvFile) {
    Get-Content $EnvFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#")) {
            $idx = $line.IndexOf("=")
            if ($idx -gt 0) {
                $k = $line.Substring(0, $idx).Trim()
                $v = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
                if ($k -and $v -and -not [System.Environment]::GetEnvironmentVariable($k, "Process")) {
                    [System.Environment]::SetEnvironmentVariable($k, $v, "Process")
                }
            }
        }
    }
}

# 自动探测可用 Python 3.11（优先 .venv -> Conda -> 系统真实 Python，自动跳过 WindowsApps 占位符）
$pythonCandidates = @(
    (Join-Path $WorkspaceRoot ".venv\Scripts\python.exe"),
    "C:\ProgramData\miniconda3\python.exe",
    (Join-Path $env:USERPROFILE "miniconda3\python.exe")
)
$resolvedPy = $pythonCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($resolvedPy) {
    $env:QF_PYTHON_EXE = $resolvedPy
    $pyDir = Split-Path -Parent $resolvedPy
    $pyScripts = Join-Path $pyDir "Scripts"
    $env:PATH = "$pyDir;$pyScripts;$env:PATH"
}

$env:QF_WORKSPACE_ROOT = $WorkspaceRoot
$env:OMB_DATA_DIR = $DataDir
$env:OMB_PORT = "$Port"
$env:OMB_STATIC_DIR = (Join-Path $AppDir "dist")
$env:OMB_SKILLS_DIR = (Join-Path $AppDir "skills")
if (-not $Lan -and -not $PublicUrl) {
    $env:OMB_DEV_TRUST_LOCAL_BROWSER = "1"
}

function Test-QfWebServer {
    try {
        $resp = Invoke-WebRequest -Uri "$BaseUrl/api/health" -UseBasicParsing -TimeoutSec 2
        return ($resp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

if ($Stop) {
    if (Test-Path $PidFile) {
        $savedPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1).Trim()
        if ($savedPid) {
            $proc = Get-Process -Id ([int]$savedPid) -ErrorAction SilentlyContinue
            if ($proc) {
                Stop-Process -Id $proc.Id -Force
                Write-Host "[量融智枢 Web] 已停止本地服务 (PID=$($proc.Id))。" -ForegroundColor Yellow
            }
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    } else {
        Write-Host "[量融智枢 Web] 未发现登记的后台服务。"
    }
    exit 0
}

if ($Status) {
    if (Test-QfWebServer) {
        Write-Host "[量融智枢 Web] 服务运行中：$BaseUrl" -ForegroundColor Green
        if ($resolvedPy) { Write-Host "[量融智枢 Web] Python 引擎：$resolvedPy" }
    } else {
        Write-Host "[量融智枢 Web] 服务未在 $BaseUrl 运行。" -ForegroundColor Yellow
    }
    exit 0
}

# 首次运行自动安装依赖与构建前端（已构建则直接秒启）
if (-not (Test-Path (Join-Path $AppDir "node_modules"))) {
    Write-Host "[量融智枢 Web] 首次运行，正在安装前端与服务端依赖..." -ForegroundColor Cyan
    Push-Location $AppDir
    try {
        & npm.cmd exec --yes pnpm@10.33.0 -- install
    } finally {
        Pop-Location
    }
}
if (-not (Test-Path (Join-Path $AppDir "dist\index.html"))) {
    Write-Host "[量融智枢 Web] 正在构建 Web 前端静态产物..." -ForegroundColor Cyan
    Push-Location $AppDir
    try {
        & npm.cmd exec --yes pnpm@10.33.0 -- run build
    } finally {
        Pop-Location
    }
}

# 局域网或公网反代模式前台运行，直接打印一次性配对链接与二维码
if ($Lan -or $PublicUrl) {
    $serveArgs = @(
        "--experimental-strip-types",
        (Join-Path $AppDir "server\openmausbot.ts"),
        "serve",
        "--port", "$Port",
        "--data-dir", $DataDir,
        "--no-open"
    )
    if ($Lan) { $serveArgs += "--lan" }
    if ($PublicUrl) { $serveArgs += @("--public-url", $PublicUrl) }
    Write-Host "[量融智枢 Web] 正在以远程接入模式启动（按 Ctrl+C 停止）..." -ForegroundColor Cyan
    if ($resolvedPy) { Write-Host "[量融智枢 Web] Python 引擎：$resolvedPy" -ForegroundColor DarkGray }
    Set-Location $AppDir
    & node @serveArgs
    exit $LASTEXITCODE
}

# 默认本机免配对模式：后台常驻并打开浏览器
if (-not (Test-QfWebServer)) {
    Write-Host "[量融智枢 Web] 正在启动本机 Web 服务 ($BaseUrl)..." -ForegroundColor Cyan
    $serverArgs = @(
        "--experimental-strip-types",
        (Join-Path $AppDir "server\openmausbot.ts"),
        "serve",
        "--port", "$Port",
        "--data-dir", $DataDir,
        "--no-pair",
        "--no-open"
    )
    $logOut = Join-Path $WorkspaceRoot ".runtime\qf-web-server.out.log"
    $logErr = Join-Path $WorkspaceRoot ".runtime\qf-web-server.err.log"
    $proc = Start-Process -FilePath "node" -ArgumentList $serverArgs -WorkingDirectory $AppDir -WindowStyle Hidden -RedirectStandardOutput $logOut -RedirectStandardError $logErr -PassThru
    Set-Content -Path $PidFile -Value "$($proc.Id)" -Encoding ASCII

    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-QfWebServer) {
            $ready = $true
            break
        }
    }
    if (-not $ready) {
        Write-Error "[量融智枢 Web] 服务启动超时，请检查日志：$logErr"
        exit 1
    }
}

# 若尚未初始化四角色团队，自动完成幂等装配
if (-not (Test-Path (Join-Path $DataDir "bots.json"))) {
    Write-Host "[量融智枢 Web] 首次启动，正在装配四角色量子金融专家团队..." -ForegroundColor Cyan
    & node (Join-Path $PSScriptRoot "bootstrap_qf_bot.mjs") --port $Port
}

Write-Host "[量融智枢 Web] 已就绪：$BaseUrl" -ForegroundColor Green
if ($resolvedPy) { Write-Host "[量融智枢 Web] 已挂载工作区工具与 Python 引擎：$resolvedPy" -ForegroundColor DarkGray }
if (-not $NoOpen) {
    Start-Process $BaseUrl
}
