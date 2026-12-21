param(
  [string]$Mode = "",
  [string]$Out = "E:\tmp\ui-shot.png",
  [int]$WaitMs = 6000
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
}
"@

[W]::SetProcessDPIAware() | Out-Null
$exe = "E:\漫剧工作流\_oneclick\漫剧桌面版-一键安装.exe"
if ($Mode.Length -gt 0) { $p = Start-Process -FilePath $exe -ArgumentList @("-Mode", $Mode) -PassThru }
else { $p = Start-Process -FilePath $exe -PassThru }
Start-Sleep -Milliseconds $WaitMs
$p.Refresh()
if ($p.MainWindowHandle -eq [IntPtr]::Zero) { throw "no main window" }
[W]::ShowWindow($p.MainWindowHandle, 9) | Out-Null
[W]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 900

$r = New-Object W+RECT
[W]::GetWindowRect($p.MainWindowHandle, [ref]$r) | Out-Null
$w = $r.R - $r.L
$h = $r.B - $r.T
"window: ${w}x${h} at ($($r.L),$($r.T))"

$bmp = New-Object System.Drawing.Bitmap($w, $h)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($r.L, $r.T, 0, 0, (New-Object System.Drawing.Size($w, $h)))
$g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
"saved: $Out  " + (Get-Item -LiteralPath $Out).Length + " bytes"
if (-not $p.HasExited) { $p.Kill() }
