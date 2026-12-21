$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Out = Join-Path $Here "installer.ico"

function New-Base {
  $size = 256
  $bmp = [System.Drawing.Bitmap]::new($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
  $g.Clear([System.Drawing.Color]::Transparent)

  $pad = 8
  $w = [float]($size - 2 * $pad)
  $rad = [float]52
  $rect = [System.Drawing.RectangleF]::new([float]$pad, [float]$pad, $w, $w)
  $path = [System.Drawing.Drawing2D.GraphicsPath]::new()
  $d = [float]($rad * 2)
  $path.AddArc($rect.X, $rect.Y, $d, $d, 180, 90)
  $path.AddArc($rect.Right - $d, $rect.Y, $d, $d, 270, 90)
  $path.AddArc($rect.Right - $d, $rect.Bottom - $d, $d, $d, 0, 90)
  $path.AddArc($rect.X, $rect.Bottom - $d, $d, $d, 90, 90)
  $path.CloseFigure()
  $c1 = [System.Drawing.Color]::FromArgb(255, 46, 124, 240)
  $c2 = [System.Drawing.Color]::FromArgb(255, 16, 82, 200)
  $brush = [System.Drawing.Drawing2D.LinearGradientBrush]::new($rect, $c1, $c2, [float]55)
  $g.FillPath($brush, $path)

  $white = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::White)
  $p1 = [System.Drawing.PointF]::new([float]100, [float]72)
  $p2 = [System.Drawing.PointF]::new([float]100, [float]184)
  $p3 = [System.Drawing.PointF]::new([float]192, [float]128)
  $g.FillPolygon($white, @($p1, $p2, $p3))
  $g.Dispose()
  return $bmp
}

function Get-Pixels([System.Drawing.Bitmap]$bmp) {
  $w = $bmp.Width
  $h = $bmp.Height
  $r = [System.Drawing.Rectangle]::new(0, 0, $w, $h)
  $data = $bmp.LockBits($r, [System.Drawing.Imaging.ImageLockMode]::ReadOnly, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
  $stride = $data.Stride
  $buf = New-Object byte[] ($stride * $h)
  [System.Runtime.InteropServices.Marshal]::Copy($data.Scan0, $buf, 0, $buf.Length)
  $bmp.UnlockBits($data)
  return @{ bytes = $buf; stride = $stride; w = $w; h = $h }
}

function Make-Dib([System.Drawing.Bitmap]$bmp) {
  $px = Get-Pixels $bmp
  $w = $px.w
  $h = $px.h
  $stride = $px.stride
  $ms = [System.IO.MemoryStream]::new()
  $bw = [System.IO.BinaryWriter]::new($ms)
  $bw.Write([uint32]40)
  $bw.Write([int32]$w)
  $bw.Write([int32]($h * 2))
  $bw.Write([uint16]1)
  $bw.Write([uint16]32)
  $bw.Write([uint32]0)
  $bw.Write([uint32]($w * $h * 4))
  $bw.Write([int32]0)
  $bw.Write([int32]0)
  $bw.Write([uint32]0)
  $bw.Write([uint32]0)
  for ($y = $h - 1; $y -ge 0; $y--) {
    $bw.Write($px.bytes, $y * $stride, $stride)
  }
  $maskRow = [int][math]::Floor(($w + 31) / 32) * 4
  $mask = New-Object byte[] ($maskRow * $h)
  $bw.Write($mask)
  $bw.Flush()
  $out = $ms.ToArray()
  $bw.Dispose()
  $ms.Dispose()
  return $out
}

$sizes = @(256, 128, 64, 48, 32, 16)
$base = New-Base
$images = @()
foreach ($sz in $sizes) {
  if ($sz -eq 256) { $b = $base }
  else {
    $b = [System.Drawing.Bitmap]::new($sz, $sz, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $gg = [System.Drawing.Graphics]::FromImage($b)
    $gg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $gg.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $gg.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
    $gg.DrawImage($base, [System.Drawing.Rectangle]::new(0, 0, $sz, $sz))
    $gg.Dispose()
  }
  $images += , (Make-Dib $b)
  if ($sz -ne 256) { $b.Dispose() }
}
$base.Dispose()

$fs = [System.IO.File]::Create($Out)
$bw = [System.IO.BinaryWriter]::new($fs)
$bw.Write([uint16]0)
$bw.Write([uint16]1)
$bw.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
  $sz = $sizes[$i]
  $bytes = $images[$i]
  $dim = if ($sz -ge 256) { 0 } else { $sz }
  $bw.Write([byte]$dim)
  $bw.Write([byte]$dim)
  $bw.Write([byte]0)
  $bw.Write([byte]0)
  $bw.Write([uint16]1)
  $bw.Write([uint16]32)
  $bw.Write([uint32]$bytes.Length)
  $bw.Write([uint32]$offset)
  $offset += $bytes.Length
}
foreach ($bytes in $images) { $bw.Write([byte[]]$bytes) }
$bw.Flush()
$bw.Dispose()
$fs.Dispose()
Write-Host ("installer.ico  " + (Get-Item -LiteralPath $Out).Length + " bytes")
