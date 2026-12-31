# install.cmd、update.cmd、stop.cmd、chat.cmd 的實際內容。可以重複執行：已填好的設定不會被改掉，資料不會被刪除。
param([Parameter(Mandatory)][ValidateSet('install', 'update', 'stop', 'chat', 'bridge')][string]$Action, [string]$Site)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root '.env'
$Project = 'tw-stock-quant'
Set-Location $Root

function Write-Step([string]$Text) { Write-Host "`n== $Text" -ForegroundColor Cyan }
function Write-Good([string]$Text) { Write-Host "   $Text" -ForegroundColor Green }
function Write-Note([string]$Text) { Write-Host "   $Text" -ForegroundColor Yellow }
function Stop-Setup([string]$Text) { Write-Host "`n$Text" -ForegroundColor Red; exit 1 }

# PowerShell 5.1 會把外部程式的 stderr 當成錯誤，所以靜音的檢查交給 cmd
function Test-Command([string]$Line) { cmd /c "$Line >nul 2>&1"; return $LASTEXITCODE -eq 0 }

function Read-EnvValue([string]$Name) {
    foreach ($line in [IO.File]::ReadAllLines($EnvFile)) {
        if ($line -match "^\s*$Name\s*=(.*)$") { return $Matches[1].Trim().Trim('"', "'") }
    }
    return ''
}

function Save-EnvValue([string]$Name, [string]$Value) {
    $lines = [Collections.Generic.List[string]][IO.File]::ReadAllLines($EnvFile)
    $index = $lines.FindIndex([Predicate[string]] { param($l) $l -match "^\s*$Name\s*=" })
    if ($index -lt 0) { $index = $lines.FindIndex([Predicate[string]] { param($l) $l -match "^#\s*$Name=" }) }
    if ($index -lt 0) { $lines.Add("$Name=$Value") } else { $lines[$index] = "$Name=$Value" }
    # 不加 BOM，否則 Docker Compose 讀不到第一行
    [IO.File]::WriteAllText($EnvFile, ($lines -join "`n") + "`n", (New-Object Text.UTF8Encoding $false))
}

function New-Secret([int]$Bytes) {
    $data = New-Object byte[] $Bytes
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($data); $random.Dispose()
    return -join ($data | ForEach-Object { $_.ToString('x2') })
}

# 回傳 ok、bad（來源明確拒絕）或 unknown（連不上，不能說金鑰錯）
function Test-Key([string]$Url, [hashtable]$Headers) {
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $Url -Headers $Headers -TimeoutSec 15 | Out-Null
        return 'ok'
    } catch {
        $response = $_.Exception.Response
        if ($response -and [int]$response.StatusCode -in 400, 401, 403) { return 'bad' }
        return 'unknown'
    }
}

function Request-Key([string]$Name, [string]$Label, [string]$Page, [string]$Why, [bool]$Required, [scriptblock]$Check) {
    Write-Step "$Label 金鑰"
    if (Read-EnvValue $Name) { Write-Good '已經填過，沿用原本的'; return }
    Write-Host "   $Why"
    Write-Host "   免費申請：$Page"
    while ($true) {
        $hint = if ($Required) { '貼上金鑰後按 Enter（還沒有的話直接按 Enter，之後再跑一次 install.cmd）' } else { '貼上金鑰後按 Enter（不填直接按 Enter）' }
        $key = (Read-Host "   $hint").Trim().Trim('"', "'")
        if (-not $key) { Write-Note '先跳過'; return }
        if ($key -match '[\s#$]') { Write-Note '金鑰不會有空白、# 或 $，請重新複製'; continue }
        $result = & $Check $key
        if ($result -eq 'bad') { Write-Note '這組金鑰被拒絕，請確認有完整複製'; continue }
        Save-EnvValue $Name $key
        if ($result -eq 'ok') { Write-Good '金鑰可以用，已儲存' } else { Write-Note '現在連不上對方網站，無法確認金鑰對不對。先儲存，之後可以在管理頁看有沒有抓到資料' }
        return
    }
}

function Confirm-Docker {
    Write-Step '檢查 Docker'
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Start-Process 'https://docs.docker.com/desktop/setup/install/windows-install/'
        Stop-Setup '還沒安裝 Docker Desktop。已經打開下載頁，裝好（可能要重新開機）後，再執行一次。'
    }
    if (-not (Test-Command 'docker info')) {
        $app = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (Test-Path $app) { Write-Host '   正在啟動 Docker Desktop，最多等 3 分鐘…'; Start-Process $app }
        for ($i = 0; $i -lt 36 -and -not (Test-Command 'docker info'); $i++) { Start-Sleep -Seconds 5 }
        if (-not (Test-Command 'docker info')) { Stop-Setup 'Docker 沒有啟動。請打開 Docker Desktop，等左下角顯示執行中，再執行一次。' }
    }
    if (-not (Test-Command 'docker compose version')) { Stop-Setup 'Docker 版本太舊，請更新 Docker Desktop。' }
    Write-Good 'Docker 正常'
}

function Test-Running { return [bool](docker compose -p $Project ps -q frontend) }

function Select-Port {
    if (Test-Running) { return }
    $saved = Read-EnvValue 'PORT'
    $port = if ($saved) { [int]$saved } else { 3000 }
    $used = @([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | ForEach-Object { $_.Port })
    if ($port -notin $used) { return }
    $free = $port
    while ($free -in $used) { $free++ }
    Write-Note "$port 埠已經被其他程式使用，改用 $free"
    Save-EnvValue 'PORT' "$free"
}

function Start-App {
    Write-Step '建立並啟動（第一次約 5 到 10 分鐘，請不要關掉視窗）'
    # 先建置再啟動；合在一起時會先嘗試下載不存在的映像，跳出嚇人但無害的錯誤
    docker compose -p $Project build
    if ($LASTEXITCODE -eq 0) { docker compose -p $Project up -d --no-build --wait }
    if ($LASTEXITCODE -ne 0) { Stop-Setup "啟動失敗，錯誤在上面。修正後再執行一次，已填的設定會保留。" }
    $port = Read-EnvValue 'PORT'
    if (-not $port) { $port = '3000' }
    Write-Good "已啟動：http://localhost:$port"
    return "http://localhost:$port"
}

function Install-App {
    if (-not (Test-Path $EnvFile)) { Copy-Item (Join-Path $Root '.env.example') $EnvFile }
    Request-Key 'FUGLE_API_KEY' 'Fugle' 'https://developer.fugle.tw' '股價與 K 線用。沒有的話看不到個股走勢，也沒有技術面名單。' $true {
        param($key) Test-Key 'https://api.fugle.tw/marketdata/v1.0/stock/intraday/ticker/2330' @{ 'X-API-KEY' = $key }
    }
    Request-Key 'FINMIND_TOKEN' 'FinMind' 'https://finmindtrade.com' '財報與籌碼用。可以不填，但第一次補財報會從約 9 小時變成約 16 小時。' $false {
        param($key) Test-Key 'https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockDividend&data_id=2330&start_date=2026-01-01' @{ Authorization = "Bearer $key" }
    }
    foreach ($item in @(@('ADMIN_PASSWORD', 8), @('MCP_TOKEN', 32))) {
        if (-not (Read-EnvValue $item[0])) { Save-EnvValue $item[0] (New-Secret $item[1]) }
    }
    Select-Port
    $url = @(Start-App)[-1]

    Write-Step '模擬交易'
    Write-Host '   用假錢照真實行情自動買賣，不會真的下單。兩個帳戶各 100 萬：「台股選股分析」和「All In 0050」。'
    if ((Read-Host '   要開戶嗎？(Y/N)').Trim() -match '^(y|yes|是|要)$') {
        foreach ($kind in 'benchmark', 'rule') { docker compose -p $Project exec -T -e PYTHONIOENCODING=utf-8 paper-engine python -m backend.paper.accounts open $kind }
    } else { Write-Note '沒有開戶，之後再執行 install.cmd 就能開' }

    Write-Step '完成'
    Register-Bridge
    Write-Host "   網站：$url"
    Write-Host "   管理頁密碼：$(Read-EnvValue 'ADMIN_PASSWORD')（左下角「管理」，也存在 .env）"
    Write-Host '   第一次會自動抓資料：個股與大盤馬上能看，技術面名單約 1 小時，基本面名單約 9 小時以上。'
    Write-Host '   電腦要開著、不要睡眠，才會更新資料和模擬交易。'
    Write-Host '   想在網站裡問 AI：左下角「設定 → AI agent」。完整說明在 docs\manual.md。'
    Write-Note '.env 裡是你的個人金鑰，不要傳給別人。'
    Start-Process $url
}

function Update-App {
    if (-not (Test-Path $EnvFile)) { Stop-Setup '還沒安裝過，請先執行 install.cmd。' }
    Write-Step '下載新版'
    if (-not (Test-Path (Join-Path $Root '.git')) -or -not (Get-Command git -ErrorAction SilentlyContinue)) {
        Stop-Setup '這份不是用 git 下載的，沒辦法自動更新。請重新下載專案，把原本的 .env 複製過去，再執行 install.cmd；資料會保留。'
    }
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) { Stop-Setup '下載失敗，錯誤在上面。如果改過程式，請先處理自己的修改。' }
    Start-App | Out-Null
}

# 網頁聊天的轉接程式：讓網站找到這台電腦上的 Claude Code、Codex。不常駐：設定頁按「尋找」時，
# 瀏覽器用 tw-stock-chat: 連結叫 Windows 啟動它，30 分鐘沒用就自己結束
$Protocol = 'HKCU:\Software\Classes\tw-stock-chat'

function Stop-Bridge {
    Get-CimInstance Win32_Process -Filter "Name = 'node.exe'" | Where-Object { $_.CommandLine -like '*agent-bridge.mjs*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
}

function Get-SiteUrl {
    if ($Site) { return $Site }
    $port = Read-EnvValue 'PORT'
    if ($port) { return "http://localhost:$port" } else { return 'http://localhost:3000' }
}

function Start-Bridge {
    Stop-Bridge
    Start-Process node -ArgumentList "`"$(Join-Path $PSScriptRoot 'agent-bridge.mjs')`" $(Get-SiteUrl)" -WorkingDirectory $Root -WindowStyle Hidden
}

function Register-Bridge {
    New-Item "$Protocol\shell\open\command" -Force | Out-Null
    Set-ItemProperty $Protocol '(default)' 'URL:tw-stock-chat'
    Set-ItemProperty $Protocol 'URL Protocol' ''
    # 不接收連結內容（%1）：任何網站都能點這個連結，只能讓它啟動固定的程式
    Set-ItemProperty "$Protocol\shell\open\command" '(default)' "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $PSScriptRoot 'windows.ps1')`" bridge $Site".TrimEnd()
    Stop-Bridge # 舊的可能還在用原本的網址
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Write-Note '想在網站裡用 Claude Code 或 Codex 回答，要先安裝 Node.js：https://nodejs.org' }
}

# 網站在別台電腦時用 chat.cmd 網址，執行一次就好
function Connect-Site {
    if (-not (Test-Path $EnvFile) -or -not (Read-EnvValue 'MCP_TOKEN')) { Stop-Setup '.env 沒有 MCP_TOKEN，要和網站使用同一組。' }
    Write-Step 'AI 聊天'
    Register-Bridge
    Write-Good "設定好了。到 $(Get-SiteUrl) 的「設定 → AI agent」選「本機 CLI」，按「尋找」"
}

if (-not (Test-Path (Join-Path $Root '.env.example'))) { Stop-Setup '找不到 .env.example，請確認是在完整的專案資料夾裡執行。' }
if ($Action -eq 'chat') { Connect-Site; exit 0 }
if ($Action -eq 'bridge') { Start-Bridge; exit 0 }
Confirm-Docker
switch ($Action) {
    'install' { Install-App }
    'update' { Update-App }
    'stop' {
        Write-Step '停止'
        Stop-Bridge
        docker compose -p $Project stop
        if ($LASTEXITCODE -ne 0) { Stop-Setup '停止失敗，錯誤在上面。' }
        Write-Good '已停止，資料保留。要再啟動請執行 install.cmd。'
    }
}
