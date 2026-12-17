# Build Reconix-Setup-3.2.0.exe
# The installer carries the Windows app, the compare package, and Python.
$ErrorActionPreference = "Stop"

$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $installerDir
$version = "3.2.0"
$pythonVersion = "3.12.10"
$cache = Join-Path $installerDir "cache"
$runtimeCache = Join-Path $cache "runtime"
$stage = Join-Path $root "dist\stage"
$release = Join-Path $root "flutter_app\build\windows\x64\runner\Release"
$iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"

New-Item -ItemType Directory -Force -Path $cache | Out-Null

Write-Host "Building the Windows app..."
$env:ARYABHANGY_ROOT = $root
Push-Location (Join-Path $root "flutter_app")
try {
  flutter build windows --release
} finally {
  Pop-Location
}
if (-not (Test-Path (Join-Path $release "aryabhangy_compare.exe"))) {
  throw "The release build did not produce aryabhangy_compare.exe."
}

$openpyxl = Join-Path $runtimeCache "Lib\site-packages\openpyxl\__init__.py"
if (-not (Test-Path $openpyxl)) {
  Write-Host "Preparing Python $pythonVersion..."
  $zip = Join-Path $cache "python-$pythonVersion-embed-amd64.zip"
  $pipScript = Join-Path $cache "get-pip.py"
  if (-not (Test-Path $zip)) {
    Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$pythonVersion/python-$pythonVersion-embed-amd64.zip" -OutFile $zip
  }
  if (-not (Test-Path $pipScript)) {
    Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $pipScript
  }
  if (Test-Path $runtimeCache) {
    Remove-Item $runtimeCache -Recurse -Force
  }
  Expand-Archive -Path $zip -DestinationPath $runtimeCache
  $pth = Get-ChildItem $runtimeCache -Filter "python*._pth" | Select-Object -First 1
  if (-not $pth) {
    throw "The Python runtime has no ._pth file."
  }
  $zipLine = @(Get-Content $pth.FullName | Where-Object { $_ -match "^python.*\.zip" }) | Select-Object -First 1
  if (-not $zipLine) {
    $zipLine = "python312.zip"
  }
  @(
    $zipLine
    "."
    ".."
    "Lib\site-packages"
    "import site"
  ) | Set-Content -Path $pth.FullName -Encoding ascii
  & (Join-Path $runtimeCache "python.exe") $pipScript --no-warn-script-location
  if ($LASTEXITCODE -ne 0) {
    throw "get-pip failed."
  }
  & (Join-Path $runtimeCache "python.exe") -m pip install "openpyxl==3.1.5" "tzdata" --no-warn-script-location
  if ($LASTEXITCODE -ne 0) {
    throw "openpyxl/tzdata install failed."
  }
}

# Always ensure tzdata is present (cached runtimes may predate this dependency).
$tzdata = Join-Path $runtimeCache "Lib\site-packages\tzdata\__init__.py"
if (-not (Test-Path $tzdata)) {
  Write-Host "Installing tzdata into the bundled Python runtime..."
  & (Join-Path $runtimeCache "python.exe") -m pip install "tzdata" --no-warn-script-location
  if ($LASTEXITCODE -ne 0) {
    throw "tzdata install failed."
  }
}

$pth = Get-ChildItem $runtimeCache -Filter "python*._pth" | Select-Object -First 1
if (-not $pth) {
  throw "The Python runtime has no ._pth file."
}
$zipLine = @(Get-Content $pth.FullName | Where-Object { $_ -match "^python.*\.zip" }) | Select-Object -First 1
if (-not $zipLine) {
  $zipLine = "python312.zip"
}
@(
  $zipLine
  "."
  ".."
  "Lib\site-packages"
  "import site"
) | Set-Content -Path $pth.FullName -Encoding ascii

Write-Host "Staging files..."
if (Test-Path $stage) {
  Remove-Item $stage -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Item (Join-Path $release "*") $stage -Recurse
foreach ($extra in @("runtime", "compare")) {
  $dest = Join-Path $stage $extra
  if (Test-Path $dest) {
    Remove-Item $dest -Recurse -Force
  }
}
Copy-Item $runtimeCache (Join-Path $stage "runtime") -Recurse
$compareStage = Join-Path $stage "compare"
New-Item -ItemType Directory -Force -Path $compareStage | Out-Null
Copy-Item (Join-Path $root "compare\*.py") $compareStage

# Bake secrets into the package (not from git). Prefer process env, else
# the local gitignored .env next to the repo root.
$jcToken = [string]$env:LIVE_JC_TOKEN
$voucherToken = [string]$env:LIVE_WRITE_TOKEN
$supabaseUrl = [string]$env:SUPABASE_URL
$supabaseKey = [string]$env:SUPABASE_ANON_KEY
$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
  Get-Content $envFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) { return }
    $parts = $line.Split("=", 2)
    $key = $parts[0].Trim()
    $val = $parts[1].Trim().Trim('"').Trim("'")
    if ($key -eq "LIVE_JC_TOKEN" -and -not $jcToken) { $jcToken = $val }
    if ($key -eq "LIVE_WRITE_TOKEN" -and -not $voucherToken) { $voucherToken = $val }
    if ($key -eq "SUPABASE_URL" -and -not $supabaseUrl) { $supabaseUrl = $val }
    if ($key -eq "SUPABASE_ANON_KEY" -and -not $supabaseKey) { $supabaseKey = $val }
  }
}
if (-not $jcToken -or -not $voucherToken) {
  throw "Set LIVE_JC_TOKEN and LIVE_WRITE_TOKEN in the environment or in $envFile before building."
}
if (-not $supabaseUrl -or -not $supabaseKey) {
  throw "Set SUPABASE_URL and SUPABASE_ANON_KEY in the environment or in $envFile before building."
}
@(
  "LIVE_JC_TOKEN=$jcToken"
  "LIVE_WRITE_TOKEN=$voucherToken"
  "SUPABASE_URL=$supabaseUrl"
  "SUPABASE_ANON_KEY=$supabaseKey"
) | Set-Content -Path (Join-Path $stage ".env") -Encoding ascii
Write-Host "Staged Tracksheet and Supabase secrets into the package .env."

$python = Join-Path $stage "runtime\python.exe"
Push-Location $stage
try {
  & $python -c "import compare.worker, openpyxl; from zoneinfo import ZoneInfo; ZoneInfo('Asia/Kolkata'); print('bundle-ok')"
  if ($LASTEXITCODE -ne 0) {
    throw "The staged Python compare did not import."
  }
} finally {
  Pop-Location
}

Write-Host "Compiling the installer..."
& $iscc (Join-Path $installerDir "aryabhangy.iss")
if ($LASTEXITCODE -ne 0) {
  throw "Inno Setup failed."
}

$setup = Join-Path $root "dist\Reconix-Setup-$version.exe"
if (-not (Test-Path $setup)) {
  throw "Installer was not written."
}
Write-Host "Installer: $setup"
