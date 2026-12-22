param([switch]$Automated, [ValidateSet('codex', 'workbuddy', 'deepseek-harness')][string]$HostName, [switch]$Web)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
if ($Web -and ($Automated -or $HostName)) { throw '请单独启动本机网页。' }
if ($Automated -and -not $HostName) { throw '自动安装须指定 deepseek-harness、workbuddy 或 codex 宿主。' }
$bundle = Split-Path -Parent $MyInvocation.MyCommand.Path
$app = if ($env:TRIMATE_APP_HOME) { $env:TRIMATE_APP_HOME } else {
  Join-Path $env:LOCALAPPDATA 'AthleteGrowth'
}
$venv = Join-Path $app 'venv'
$wheels = @(Get-ChildItem -LiteralPath $bundle -Filter 'athlete_growth-*.whl' -File)
if ($wheels.Count -ne 1) { throw '安装包缺少产品文件或混有多个版本，请将新 ZIP 完整解压到空目录。' }
$wheel = $wheels[0]
$python = Join-Path $venv 'Scripts\python.exe'
$cli = Join-Path $venv 'Scripts\athlete-growth.exe'
function Get-TrimateWebStatus {
  $status = & $python -I (Join-Path $bundle 'check-web-install.py') $wheel.FullName $cli
  if ($LASTEXITCODE -ne 0) { throw '无法核对现有安装版本，请检查安装目录。' }
  return $status
}
if ($Web -and (Test-Path -LiteralPath $python)) {
  if ((Get-TrimateWebStatus) -eq 'ready') {
    & $cli web --open
    exit $LASTEXITCODE
  }
  Write-Host '正在更新 Trimate 网页，保留现有个人档案。'
}
New-Item -ItemType Directory -Path $app -Force | Out-Null
Write-Host '正在安装Trimate。首次安装需要联网下载 Python 环境和依赖。'

$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
if ($uvCommand) {
  $uv = $uvCommand.Source
} else {
  $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
  if (-not (Test-Path -LiteralPath $uv)) {
    $installer = Join-Path $app 'uv-install.ps1'
    Invoke-WebRequest -Uri 'https://astral.sh/uv/install.ps1' -OutFile $installer -UseBasicParsing
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installer
    if ($LASTEXITCODE -ne 0) { throw 'Python 环境安装器未完成。' }
  }
}
if (-not (Test-Path -LiteralPath $uv)) { throw '找不到 uv，请检查网络后重试。' }

if (-not (Test-Path -LiteralPath $python)) {
  & $uv venv --python 3.12 $venv
  if ($LASTEXITCODE -ne 0) { throw '创建 Python 环境失败。' }
}
& $uv pip install --reinstall-package athlete-growth --python $python $wheel.FullName
if ($LASTEXITCODE -ne 0) { throw '安装产品依赖失败。' }

if (-not (Test-Path -LiteralPath $cli)) { throw '安装未完成：找不到产品入口。' }
if ($Web) {
  if ((Get-TrimateWebStatus) -ne 'ready') { throw '安装后网页版本核对失败，请关闭旧服务后重新安装。' }
  & $cli web --open
  exit $LASTEXITCODE
}
Copy-Item -LiteralPath (Join-Path $bundle 'Start-Windows.ps1') -Destination $app -Force
Copy-Item -LiteralPath (Join-Path $bundle 'Start-Windows.cmd') -Destination $app -Force
Copy-Item -LiteralPath (Join-Path $bundle 'Uninstall-Windows.ps1') -Destination $app -Force
Copy-Item -LiteralPath (Join-Path $bundle 'Uninstall-Windows.cmd') -Destination $app -Force
if (-not $Automated -and -not $HostName) {
  $choice = Read-Host '使用客户端：1 DeepSeek Harness；2 WorkBuddy；3 Codex（默认 1）'
  switch ($choice) {
    '2' { $HostName = 'workbuddy' }
    '3' { $HostName = 'codex' }
    default { $HostName = 'deepseek-harness' }
  }
}
& $python (Join-Path $bundle 'bootstrap-local.py') --host $HostName --cli $cli
if ($LASTEXITCODE -ne 0) { throw '本地档案、宿主入口或 MCP 自检未完成。' }
if ($Automated) { exit 0 }
Write-Host '本机安装与自检完成。请在所选客户端打开上方 workspace 目录，信任后新建对话。'
Write-Host '设备授权可在首次对话中按需完成。'
