param(
  [Parameter(Mandatory=$true)][ValidateSet('deepseek-harness', 'workbuddy')][string]$HostName,
  [string]$Version = '1.19.0',
  [switch]$DownloadOnly
)
$ErrorActionPreference = 'Stop'
$releaseVersion = $Version -creplace '^V', ''
if ($releaseVersion -notmatch '^\d+\.\d+\.\d+$') { throw '必须指定明确版本号，例如 1.19.0。' }
$downloadRoot = Join-Path ([IO.Path]::GetTempPath()) ('trimate-github-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $downloadRoot | Out-Null
$asset = "Trimate-V$releaseVersion.zip"
$baseUrl = "https://github.com/haoqizhu1998/Trimate-Engine/releases/download/V$releaseVersion"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
foreach ($name in @($asset, 'SHA256SUMS.txt')) {
  Invoke-WebRequest -UseBasicParsing -TimeoutSec 180 -Uri "$baseUrl/$name" -OutFile (Join-Path $downloadRoot $name)
}
$pattern = '^([0-9a-f]{64})  ' + [Regex]::Escape($asset) + '$'
$records = @(Get-Content -LiteralPath (Join-Path $downloadRoot 'SHA256SUMS.txt') | Where-Object { $_ -cmatch $pattern })
if ($records.Count -ne 1) { throw 'Release 校验记录缺失或重复，已停止安装。' }
$expected = $records[0].Substring(0, 64)
$archive = Join-Path $downloadRoot $asset
$actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -cne $expected) { throw '安装包 SHA-256 不匹配，已停止安装。' }
$bundle = Join-Path $downloadRoot 'bundle'
Expand-Archive -LiteralPath $archive -DestinationPath $bundle
$release = Get-Content -LiteralPath (Join-Path $bundle 'release.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($release.release_version -cne $releaseVersion) { throw '包内版本与 Release 不一致，已停止安装。' }
if ($DownloadOnly) { Write-Output $bundle; exit 0 }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $bundle 'install\Windows\Install-Windows.ps1') -Automated -HostName $HostName
if ($LASTEXITCODE -ne 0) { throw '本机安装未完成，请保留错误信息并重试。' }
