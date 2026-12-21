param(
  [switch]$SkipZip,
  [switch]$SkipCompile
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Base = Split-Path -Parent $Here
$PackSrc = Join-Path $Base "安装包\漫剧桌面版"
$LiteSrc = Join-Path $Base "轻装版\漫剧桌面版-轻装版"
$PackZip = Join-Path $Here "pack.zip"
$LiteZip = Join-Path $Here "lite.zip"
$OutExe = Join-Path $Here "漫剧桌面版-一键安装.exe"

function Make-Zip([string]$src, [string]$dst) {
  if (-not (Test-Path -LiteralPath $src)) { throw "源目录不存在：$src" }
  if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Force }
  $root = (Resolve-Path -LiteralPath $src).Path.TrimEnd([char]92)
  $rootLen = $root.Length + 1
  $fs = [System.IO.File]::Create($dst)
  $zip = New-Object System.IO.Compression.ZipArchive($fs, [System.IO.Compression.ZipArchiveMode]::Create)
  $count = 0
  $bytes = 0
  try {
    $files = Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue
    foreach ($f in $files) {
      $full = $f.FullName
      if ($full.Length -le $rootLen) { continue }
      $rel = $full.Substring($rootLen)
      $low = $rel.ToLowerInvariant()
      if ($low -eq "install.json") { continue }
      if ($low.Contains("__pycache__")) { continue }
      if ($low.EndsWith(".pyc")) { continue }
      if ($low.Contains(".bak-install-")) { continue }
      if ($low.Contains("data\settings.json")) { continue }
      if ($low.Contains("data\browser-profile")) { continue }
      if ($low.Contains("deepseek api.txt")) { continue }
      $entry = $zip.CreateEntry($rel.Replace([char]92, [char]47), [System.IO.Compression.CompressionLevel]::Fastest)
      $out = $entry.Open()
      $in = [System.IO.File]::Open($full, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
      try { $in.CopyTo($out, 262144) } finally { $in.Dispose(); $out.Dispose() }
      $count++
      $bytes += $f.Length
    }
  }
  finally {
    $zip.Dispose()
    $fs.Dispose()
  }
  $sz = (Get-Item -LiteralPath $dst).Length
  Write-Host ("  " + (Split-Path -Leaf $dst) + "  files=" + $count + "  raw=" + [math]::Round($bytes / 1MB, 1) + "MB  zip=" + [math]::Round($sz / 1MB, 1) + "MB")
}

if (-not $SkipZip) {
  Write-Host "== 打包负载 =="
  Make-Zip $PackSrc $PackZip
  Make-Zip $LiteSrc $LiteZip
}

if (-not $SkipCompile) {
  Write-Host "== 编译安装器 =="
  $csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
  if (-not (Test-Path -LiteralPath $csc)) { throw "找不到 csc.exe：$csc" }
  $refs = @(
    "/r:System.dll",
    "/r:System.Core.dll",
    "/r:System.Drawing.dll",
    "/r:System.Windows.Forms.dll",
    "/r:System.IO.Compression.dll",
    "/r:System.IO.Compression.FileSystem.dll"
  )
  $args = @(
    "/nologo",
    "/target:winexe",
    "/platform:anycpu",
    "/optimize+",
    "/codepage:65001",
    "/win32manifest:$Here\installer.manifest",
    "/win32icon:$Here\installer.ico",
    "/out:$OutExe"
  ) + $refs + @(
    "/resource:$PackZip,pack.zip",
    "/resource:$LiteZip,lite.zip",
    "$Here\Installer.cs"
  )
  if (Test-Path -LiteralPath $OutExe) { Remove-Item -LiteralPath $OutExe -Force }
  $t0 = Get-Date
  & $csc @args
  if ($LASTEXITCODE -ne 0) { throw "编译失败，退出码 $LASTEXITCODE" }
  $secs = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
  $sz = (Get-Item -LiteralPath $OutExe).Length
  Write-Host ("  " + (Split-Path -Leaf $OutExe) + "  " + [math]::Round($sz / 1MB, 1) + "MB  (" + $secs + "s)")
}
Write-Host "== 完成 =="
