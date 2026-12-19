# StockSense AI: one-click start for Windows (called by START-STOCKSENSE.bat).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
function Say($m) { Write-Host ""; Write-Host $m -ForegroundColor Cyan }

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Say "Docker Desktop is not installed."
  Write-Host "1. Download and install it from https://www.docker.com/products/docker-desktop/"
  Write-Host "2. Open Docker Desktop once and wait until it says it is running."
  Write-Host "3. Double-click START-STOCKSENSE again."
  Start-Process "https://www.docker.com/products/docker-desktop/"
  exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
  Say "Starting Docker Desktop..."
  $dd = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
  if (Test-Path $dd) { Start-Process $dd }
  for ($i = 0; $i -lt 60; $i++) { Start-Sleep 3; docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
  if ($LASTEXITCODE -ne 0) { Say "Docker is not running. Open Docker Desktop, wait until it is running, then try again."; exit 1 }
}

function Rand([int]$n) {
  $chars = [char[]]"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
  $bytes = New-Object byte[] $n; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}
if (-not (Test-Path "backend\.env")) {
  Say "First start: creating secure settings..."
  $db = Rand 24; $secret = Rand 64; $adminpw = "Admin-" + (Rand 10)
  $kb = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($kb)
  $fernet = [Convert]::ToBase64String($kb).Replace('+', '-').Replace('/', '_')
  $utf8 = New-Object System.Text.UTF8Encoding($false)   # no BOM: Docker reads these files
  [IO.File]::WriteAllText("$PWD\.env", "DB_PASSWORD=$db`nWITH_YOLO=0`nWEB_PORT=8080`n", $utf8)
  $map = @{
    "ENVIRONMENT" = "production"; "DATABASE_URL" = "postgresql+psycopg://stock:$db@db:5432/stockai"
    "SECRET_KEY" = $secret; "ENCRYPTION_KEY" = $fernet; "COOKIE_SECURE" = "false"
    "CORS_ORIGINS" = "http://localhost:8080"; "FRONTEND_URL" = "http://localhost:8080"
    "BOOTSTRAP_SUPER_ADMIN_EMAIL" = "admin@stocksense.local"; "BOOTSTRAP_SUPER_ADMIN_PASSWORD" = $adminpw
  }
  $lines = Get-Content "backend\.env.example" | ForEach-Object {
    $k = ($_ -split "=", 2)[0]
    if ($map.ContainsKey($k)) { "$k=$($map[$k])" } else { $_ }
  }
  [IO.File]::WriteAllText("$PWD\backend\.env", (($lines -join "`n") + "`n"), $utf8)
  $txt = @"
StockSense AI - first sign-in (keep this file private)

Open:      http://localhost:8080
Username:  superadmin
Password:  $adminpw

1. Sign in, then go to Super Admin > Companies > Create company.
2. Sign out and sign in as the company admin you created.
3. Product Management > Train Object: add 3-10 photos of each product.
4. AI Chatbot Training > Product / Object Training > Train.
5. Start Capture > "Use this laptop's camera" > Start, then hold a product inside the box.

Keep backend\.env safe: it holds the keys that protect saved passwords.
"@
  [IO.File]::WriteAllText("$PWD\FIRST-LOGIN.txt", $txt, $utf8)
  Say "Your sign-in details are in FIRST-LOGIN.txt (username superadmin, password $adminpw)"
}

Say "Starting StockSense AI (the first start downloads and builds everything: 5-15 minutes)..."
$ErrorActionPreference = "Continue"
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Say "Start failed. See the messages above, or docs\TROUBLESHOOTING.md."; exit 1 }
Say "Waiting for the app to be ready..."
$ok = $false
for ($i = 0; $i -lt 100; $i++) {
  try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://localhost:8080/api/health" | Out-Null; $ok = $true; break } catch { Start-Sleep 3 }
}
if ($ok) {
  Say "StockSense AI is running at http://localhost:8080"
  Start-Process "http://localhost:8080"
  if (Test-Path "FIRST-LOGIN.txt") { Write-Host "Sign-in details: FIRST-LOGIN.txt" }
  Write-Host "To stop it later, double-click STOP-STOCKSENSE.bat."
} else {
  Say "The app did not answer yet. Run 'docker compose logs api' in this folder to see why."
}
