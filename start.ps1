# VoltCheck: one-step start on Windows.
# Creates the Python environment on first run, installs dependencies, checks .env and ClickHouse,
# starts the server and opens the app in your browser. Stop it with Ctrl+C.
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

function Write-Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

function Read-DotEnv($path) {
    $vars = @{}
    foreach ($line in Get-Content $path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
        if ($trimmed -match '^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
            $k = $Matches[1]
            $v = $Matches[2].Trim()
            if ($v -match '^"(.*)"(?:\s*#.*)?$') {
                $v = $Matches[1]
            } elseif ($v -match "^'(.*)'(?:\s*#.*)?$") {
                $v = $Matches[1]
            } else {
                $v = ($v -replace '(^|\s+)#.*$', '').Trim()
            }
            $vars[$k] = $v
        }
    }
    return $vars
}

# 1. Python
$python = $null
foreach ($cmd in @("py -3", "python")) {
    try {
        $exe, $arg = $cmd.Split(" ", 2)
        $ver = & $exe $arg -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.11") { $python = $cmd; break }
    } catch { }
}
if (-not $python) { Write-Host "Python 3.11 or newer is required. Install it from https://www.python.org/downloads/ and run this again." -ForegroundColor Red; exit 1 }

# 2. Virtual environment + dependencies (reinstalled only when requirements.txt changes)
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Step "Creating the Python environment (.venv)"
    $exe, $arg = $python.Split(" ", 2)
    & $exe $arg -m venv .venv
}
$reqHash = (Get-FileHash requirements.txt).Hash
$stamp = Join-Path $PSScriptRoot ".venv\.requirements.sha256"
if (-not (Test-Path $stamp) -or (Get-Content $stamp -ErrorAction SilentlyContinue) -ne $reqHash) {
    Write-Step "Installing dependencies (first run takes a minute)"
    & $venvPy -m pip install --disable-pip-version-check -q -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "Installing dependencies failed. Check your internet connection and try again." -ForegroundColor Red; exit 1 }
    Set-Content -Path $stamp -Value $reqHash -Encoding ascii
}

# 3. .env
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Step "Created .env from .env.example"
}
$envVars = Read-DotEnv ".env"
if ($envVars["GEMINI_MOCK"] -match '^(?i)(1|true|yes|on)$') {
    Write-Host "GEMINI_MOCK=true is set in .env. Dry runs are only for the automated tests: remove that line and start again." -ForegroundColor Red
    exit 1
}
if (-not $envVars["GEMINI_API_KEY"]) {
    Write-Host ""
    Write-Host "No GEMINI_API_KEY in .env. VoltCheck needs one to run." -ForegroundColor Yellow
    Write-Host "Paste your Gemini API key and press Enter (get one at https://aistudio.google.com/apikey)." -ForegroundColor Yellow
    $key = Read-Host "Gemini API key"
    if (-not $key.Trim()) {
        Write-Host "No key entered. Add GEMINI_API_KEY to .env and start again." -ForegroundColor Red
        exit 1
    }
    (Get-Content ".env") -replace '^\s*GEMINI_API_KEY\s*=.*$', "GEMINI_API_KEY=$($key.Trim())" | Set-Content ".env" -Encoding utf8
    Write-Step "Saved the key to .env"
}

# 4. Verify ClickHouse connectivity & bootstrap schema
$chUrl = if ($envVars["CLICKHOUSE_URL"]) { ($envVars["CLICKHOUSE_URL"] -split '#')[0].Trim() } else { "http://127.0.0.1:8123" }
Write-Step "Checking ClickHouse at $chUrl"
& $venvPy -c "from app import db; db.ping()"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Could not connect to ClickHouse at $chUrl. Verify CLICKHOUSE_URL, CLICKHOUSE_USER, CLICKHOUSE_PASSWORD, and CLICKHOUSE_DATABASE in .env." -ForegroundColor Red
    exit 1
}

# 5. Start
$hostName = if ($envVars["HOST"]) { $envVars["HOST"] } else { "127.0.0.1" }
$port = if ($envVars["PORT"]) { $envVars["PORT"] } else { "8000" }
$url = "http://$($hostName):$port"
Write-Step "Starting VoltCheck at $url  (Ctrl+C to stop)"
Start-Job -ScriptBlock { param($u) Start-Sleep -Seconds 3; Start-Process $u } -ArgumentList $url | Out-Null
& $venvPy -m uvicorn app.main:app --host $hostName --port $port
