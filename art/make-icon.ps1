# Makes icon.png (512) and icon.ico (16-256, PNG entries) with transparent rounded corners from a 1024 source.
param([string]$Source, [string]$OutDir, [double]$Radius = 176)
Add-Type -AssemblyName System.Drawing
$src = [System.Drawing.Bitmap]::FromFile($Source)
function Make([int]$s) {
    $tmp = New-Object System.Drawing.Bitmap $s, $s
    $g = [System.Drawing.Graphics]::FromImage($tmp)
    $g.InterpolationMode = 'HighQualityBicubic'; $g.PixelOffsetMode = 'HighQuality'; $g.CompositingQuality = 'HighQuality'
    $g.DrawImage($src, 0, 0, $s, $s); $g.Dispose()
    $out = New-Object System.Drawing.Bitmap $s, $s, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($out); $g.SmoothingMode = 'AntiAlias'; $g.PixelOffsetMode = 'HighQuality'
    $r = $Radius * $s / 1024; $d = 2 * $r
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $p.AddArc(0, 0, $d, $d, 180, 90); $p.AddArc($s - $d, 0, $d, $d, 270, 90); $p.AddArc($s - $d, $s - $d, $d, $d, 0, 90); $p.AddArc(0, $s - $d, $d, $d, 90, 90); $p.CloseFigure()
    $brush = New-Object System.Drawing.TextureBrush $tmp
    $g.FillPath($brush, $p); $g.Dispose(); $tmp.Dispose()
    $ms = New-Object System.IO.MemoryStream; $out.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png); $out.Dispose()
    return ,$ms.ToArray()
}
[IO.File]::WriteAllBytes((Join-Path $OutDir 'icon.png'), (Make 512))
$sizes = 16, 20, 24, 32, 40, 48, 64, 96, 128, 256
$images = foreach ($s in $sizes) { ,(Make $s) }
$fs = New-Object System.IO.MemoryStream; $w = New-Object System.IO.BinaryWriter $fs
$w.Write([uint16]0); $w.Write([uint16]1); $w.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $s = $sizes[$i]; $n = $images[$i].Length
    $w.Write([byte]($s % 256)); $w.Write([byte]($s % 256)); $w.Write([byte]0); $w.Write([byte]0)
    $w.Write([uint16]1); $w.Write([uint16]32); $w.Write([uint32]$n); $w.Write([uint32]$offset); $offset += $n
}
foreach ($img in $images) { $w.Write($img) }
$w.Flush(); [IO.File]::WriteAllBytes((Join-Path $OutDir 'icon.ico'), $fs.ToArray())
$src.Dispose()
