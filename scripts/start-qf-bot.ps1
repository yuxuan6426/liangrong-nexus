param(
    [switch]$Web,
    [switch]$Stop,
    [switch]$Status,
    [int]$Port = 8799
)

$ErrorActionPreference = "Stop"
$WorkspaceRoot = Split-Path -Parent $PSScriptRoot
$AppDir = Join-Path $WorkspaceRoot "app"
$DataDir = Join-Path $WorkspaceRoot ".runtime\qf-bot-data"
$ElectronUserData = Join-Path $WorkspaceRoot ".runtime\electron-user-data"
$PidFile = Join-Path $WorkspaceRoot ".runtime\qf-bot-server.pid"
$EnvFile = Join-Path $WorkspaceRoot ".env"
$BaseUrl = "http://127.0.0.1:$Port"

New-Item -ItemType Directory -Force -Path (Join-Path $WorkspaceRoot ".runtime") | Out-Null

# 加载 D:\Q-Fintelligence\.env 到当前进程环境（不输出任何值）
if (Test-Path $EnvFile) {
    Get-Content $EnvFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#")) {
            $idx = $line.IndexOf("=")
            if ($idx -gt 0) {
                $k = $line.Substring(0, $idx).Trim()
                $v = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
                if ($k -and $v) {
                    [System.Environment]::SetEnvironmentVariable($k, $v, "Process")
                }
            }
        }
    }
}

# 将 Windows Python 3.11 .venv 注入 PATH 首位，便于所有 Bot 直接调用确定性量子金融工具链
$VenvScripts = Join-Path $WorkspaceRoot ".venv\Scripts"
if (Test-Path $VenvScripts) {
    $env:PATH = "$VenvScripts;$env:PATH"
}
$env:OMB_DATA_DIR = $DataDir
$env:OMB_PORT = "$Port"
$env:OMB_DEV_TRUST_LOCAL_BROWSER = "1"
$env:OMB_STATIC_DIR = (Join-Path $AppDir "dist")
$env:OMB_SKILLS_DIR = (Join-Path $AppDir "skills")
$env:ELECTRON_START_URL = $BaseUrl
$env:QF_ELECTRON_USER_DATA = $ElectronUserData

function Test-QfServer {
    try {
        $resp = Invoke-WebRequest -Uri "$BaseUrl/api/config" -UseBasicParsing -TimeoutSec 2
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
                Write-Host "[QF-Bot] 已停止本地后台服务 (PID=$($proc.Id))。"
            }
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    } else {
        Write-Host "[QF-Bot] 未发现登记的后台服务 PID 文件。"
    }
    exit 0
}

if ($Status) {
    if (Test-QfServer) {
        & node --experimental-strip-types (Join-Path $AppDir "server\openmausbot.ts") status --port $Port
    } else {
        Write-Host "[QF-Bot] 服务未在 $BaseUrl 运行。"
    }
    exit 0
}

# 检查前端构建产物
if (-not (Test-Path (Join-Path $AppDir "dist\index.html"))) {
    Write-Host "[QF-Bot] 首次运行缺少前端静态产物，正在构建 app/dist..."
    Push-Location $AppDir
    try {
        & npm.cmd exec -- pnpm@10.33.0 run build
    } finally {
        Pop-Location
    }
}

# 启动后台本地 Harness 服务（如尚未运行）
if (-not (Test-QfServer)) {
    Write-Host "[QF-Bot] 正在启动本地量融智枢服务 ($BaseUrl)..."
    $serverArgs = @(
        "--experimental-strip-types",
        (Join-Path $AppDir "server\openmausbot.ts"),
        "serve",
        "--port", "$Port",
        "--data-dir", $DataDir,
        "--no-pair",
        "--no-open"
    )
    $serverLogOut = Join-Path $WorkspaceRoot ".runtime\qf-bot-server.out.log"
    $serverLogErr = Join-Path $WorkspaceRoot ".runtime\qf-bot-server.err.log"
    $serverProc = Start-Process -FilePath "node" -ArgumentList $serverArgs -WorkingDirectory $AppDir -WindowStyle Hidden -RedirectStandardOutput $serverLogOut -RedirectStandardError $serverLogErr -PassThru
    Set-Content -Path $PidFile -Value "$($serverProc.Id)" -Encoding ASCII

    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-QfServer) {
            $ready = $true
            break
        }
    }
    if (-not $ready) {
        Write-Error "[QF-Bot] 服务启动超时，请检查 $serverLogErr"
        exit 1
    }
}

# 幂等同步 4 角色 Bot 小队、技能与中文偏好
& node (Join-Path $PSScriptRoot "bootstrap_qf_bot.mjs") --port $Port

if ($Web) {
    Write-Host "[QF-Bot] 已在浏览器模式就绪: $BaseUrl"
    Start-Process $BaseUrl
} else {
    $electronExe = Join-Path $AppDir "node_modules\electron\dist\electron.exe"
    if (Test-Path $electronExe) {
        Write-Host "[QF-Bot] 正在打开 Windows 桌面端窗口 (量融智枢 · QF Bot)..."
        Start-Process -FilePath $electronExe -ArgumentList @(".", "--user-data-dir=$ElectronUserData") -WorkingDirectory $AppDir
    } else {
        Write-Warning "[QF-Bot] 未找到本地 Electron 可执行文件，自动回退至浏览器打开 $BaseUrl"
        Start-Process $BaseUrl
    }
}
