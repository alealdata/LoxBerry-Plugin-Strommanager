# Builds the LoxBerry plugin ZIP: PNG icons, LF line endings, unix permissions.
#
# Online update as in the other plugins: plugin.cfg (RELEASECFG) points to release.cfg in the GitHub repo,
# this script writes release.cfg. For a new version: build, create the GitHub release v<version> with the ZIP,
# and push release.cfg only together with it - otherwise LoxBerry offers a ZIP that does not exist yet.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$repo = 'https://github.com/alealdata/LoxBerry-Plugin-Strommanager'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

# --- PNG icons (sun behind a cloud with rain, mirrors icon.svg)
foreach ($size in 64, 128, 256, 512) {
    $bmp = New-Object System.Drawing.Bitmap $size, $size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'
    $g.ScaleTransform($size / 512.0, $size / 512.0)
    $bg = New-Object System.Drawing.Drawing2D.GraphicsPath
    $r = 96
    $bg.AddArc(0, 0, 2 * $r, 2 * $r, 180, 90); $bg.AddArc(512 - 2 * $r, 0, 2 * $r, 2 * $r, 270, 90)
    $bg.AddArc(512 - 2 * $r, 512 - 2 * $r, 2 * $r, 2 * $r, 0, 90); $bg.AddArc(0, 512 - 2 * $r, 2 * $r, 2 * $r, 90, 90)
    $bg.CloseFigure()
    $g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.ColorTranslator]::FromHtml('#0b1433'))), $bg)
    # sun
    $sun = New-Object System.Drawing.SolidBrush ([System.Drawing.ColorTranslator]::FromHtml('#f7e463'))
    $pen = New-Object System.Drawing.Pen ([System.Drawing.ColorTranslator]::FromHtml('#f7e463')), 20
    $pen.StartCap = 'Round'; $pen.EndCap = 'Round'
    for ($a = 0; $a -lt 360; $a += 45) {
        $rad = $a * [Math]::PI / 180
        $g.DrawLine($pen, 200 + 78 * [Math]::Cos($rad), 188 + 78 * [Math]::Sin($rad), 200 + 104 * [Math]::Cos($rad), 188 + 104 * [Math]::Sin($rad))
    }
    $g.FillEllipse($sun, 142, 130, 116, 116)
    # cloud
    $cloud = New-Object System.Drawing.SolidBrush ([System.Drawing.ColorTranslator]::FromHtml('#eef1ff'))
    $g.FillEllipse($cloud, 210, 210, 120, 120); $g.FillEllipse($cloud, 280, 230, 110, 110)
    $g.FillEllipse($cloud, 230, 250, 150, 110); $g.FillRectangle($cloud, 250, 300, 120, 60)
    # rain
    $rain = New-Object System.Drawing.Pen ([System.Drawing.ColorTranslator]::FromHtml('#4fc1c6')), 22
    $rain.StartCap = 'Round'; $rain.EndCap = 'Round'
    foreach ($x in 236, 296, 356) { $g.DrawLine($rain, $x, 360, $x - 16, 410) }
    $pen.Dispose(); $rain.Dispose()
    $g.Dispose()
    $bmp.Save((Join-Path $root "icons\icon_$size.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
}
$version = (Select-String -Path plugin.cfg -Pattern '^VERSION=(.+)$').Matches[0].Groups[1].Value.Trim()
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force $dist | Out-Null
$zipPath = Join-Path $dist "loxberry-strommanager-$version.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

$include = @('plugin.cfg', 'LICENSE', 'README.md', 'preupgrade.sh', 'postupgrade.sh', 'postinstall.sh',
             'bin', 'config', 'cron', 'dpkg', 'icons', 'templates', 'uninstall', 'webfrontend')
$textExt = @('.cfg', '.sh', '.py', '.php', '.json', '.md', '.svg', '.html', '.js', '.css', '')
$execNames = @('preupgrade.sh', 'postupgrade.sh', 'postinstall.sh', 'solarweb.py', 'uninstall')

$zip = [System.IO.Compression.ZipFile]::Open($zipPath, 'Create')
try {
    foreach ($item in $include) {
        $files = if ((Get-Item $item).PSIsContainer) { Get-ChildItem $item -Recurse -File } else { Get-Item $item }
        foreach ($f in $files) {
            if ($f.FullName -match '__pycache__') { continue }
            $rel = $f.FullName.Substring($root.Length + 1).Replace('\', '/')
            $entry = $zip.CreateEntry($rel, 'Optimal')
            $mode = if ($execNames -contains $f.Name) { 0x81ED } else { 0x81A4 }
            $entry.ExternalAttributes = $mode -shl 16
            $bytes = [System.IO.File]::ReadAllBytes($f.FullName)
            if ($textExt -contains $f.Extension.ToLower()) {
                $txt = [System.Text.Encoding]::UTF8.GetString($bytes).Replace("`r`n", "`n")
                if ($txt.Length -gt 0 -and $txt[0] -eq [char]0xFEFF) { $txt = $txt.Substring(1) }
                if ($txt -match '/opt/loxberry') { throw "Hardcoded path in $rel" }
                $bytes = (New-Object System.Text.UTF8Encoding $false).GetBytes($txt)
            }
            $s = $entry.Open(); $s.Write($bytes, 0, $bytes.Length); $s.Close()
        }
    }
} finally { $zip.Dispose() }

# mark entries as "made by Unix" so Linux unzip applies the 0755/0644 modes
$b = [IO.File]::ReadAllBytes($zipPath)
$eocd = -1
for ($i = $b.Length - 22; $i -ge 0; $i--) {
    if ($b[$i] -eq 0x50 -and $b[$i + 1] -eq 0x4b -and $b[$i + 2] -eq 5 -and $b[$i + 3] -eq 6) { $eocd = $i; break }
}
if ($eocd -lt 0) { throw "End of central directory not found" }
$count = [BitConverter]::ToUInt16($b, $eocd + 10)
$p = [BitConverter]::ToUInt32($b, $eocd + 16)
for ($k = 0; $k -lt $count; $k++) {
    if ([BitConverter]::ToUInt32($b, $p) -ne 0x02014b50) { throw "Bad central directory entry $k" }
    $b[$p + 4] = 20; $b[$p + 5] = 3
    $p += 46 + [BitConverter]::ToUInt16($b, $p + 28) + [BitConverter]::ToUInt16($b, $p + 30) + [BitConverter]::ToUInt16($b, $p + 32)
}
[IO.File]::WriteAllBytes($zipPath, $b)
Write-Output "Built $zipPath"

$rc = "[AUTOUPDATE]`n# LoxBerry online update - written by build.ps1, do not edit by hand`n" +
      "VERSION=$version`nARCHIVEURL=$repo/releases/download/v$version/loxberry-strommanager-$version.zip`n" +
      "INFOURL=$repo/releases/tag/v$version`n"
[IO.File]::WriteAllText((Join-Path $root 'release.cfg'), $rc, (New-Object System.Text.UTF8Encoding $false))
