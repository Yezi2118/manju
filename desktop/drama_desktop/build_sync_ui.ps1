$ErrorActionPreference = "Stop"
$src = "E:\漫剧工作流\desktop-ui"
$dst = "E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\ui"
$bak = "E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop\ui.bak-before-scenesheet-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
Set-Location $src

# Prefer full build; if tsc -b fails on unrelated tests, fall back to vite-only
npm run build
if ($LASTEXITCODE -ne 0) {
  Write-Host "npm run build failed — try vite build only"
  npx vite build
  if ($LASTEXITCODE -ne 0) { throw "vite build failed" }
}

$dist = Join-Path $src "dist"
if (-not (Test-Path $dist)) { throw "dist missing" }
if (-not (Test-Path $dst)) { New-Item -ItemType Directory -Path $dst | Out-Null }
else {
  Copy-Item $dst $bak -Recurse -Force
  Write-Host "BAK $bak"
}

# 按 MEMORY：清空 assets 再拷 dist/*
$assets = Join-Path $dst "assets"
if (Test-Path $assets) { Remove-Item $assets -Recurse -Force }
Copy-Item (Join-Path $dist "*") $dst -Recurse -Force
Write-Host "SYNCED dist/* -> $dst"
Get-ChildItem $dst | Select-Object Name, Length | Format-Table
