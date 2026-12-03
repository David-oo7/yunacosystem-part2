# Yuna_Start.exe uchun ikonka yasaydi: resources\aelira.ico
# Windows'da System.Drawing (GDI+) orqali chizadi - qo'shimcha paket kerak emas.
# Ikonka ko'p o'lchamli (256/48/32/16) PNG-in-ICO formatida bo'ladi.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$resDir = Join-Path $root 'resources'
if (-not (Test-Path $resDir)) { New-Item -ItemType Directory -Path $resDir | Out-Null }
$icoPath = Join-Path $resDir 'aelira.ico'
$masterPng = Join-Path $resDir 'aelira_master.png'

# ---- 1) Master 512x512 bitmap ----
$size = 512
$bmp = New-Object System.Drawing.Bitmap $size, $size
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear([System.Drawing.Color]::Transparent)

$cx = [single]($size/2); $cy = [single]($size/2)
$r  = [single]($size*0.46)

# Tashqi magenta halo (yarim shaffof halqa)
$haloR = [single]($size*0.49)
$haloBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(90, 255, 42, 138))
$g.FillEllipse($haloBrush, [single]($cx-$haloR), [single]($cy-$haloR), [single]($haloR*2), [single]($haloR*2))

# Asosiy doira - to'q ko'mirsch
$bgBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 14, 6, 34))
$g.FillEllipse($bgBrush, [single]($cx-$r), [single]($cy-$r), [single]($r*2), [single]($r*2))

# Och sian halqa (tashqi)
$cyanPen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 25, 242, 255)), ([single]($size*0.022))
$g.DrawEllipse($cyanPen, [single]($cx-$r), [single]($cy-$r), [single]($r*2), [single]($r*2))

# Ichki magenta halqa
$magPen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(220, 255, 42, 138)), ([single]($size*0.012))
$r2 = [single]($r*0.88)
$g.DrawEllipse($magPen, [single]($cx-$r2), [single]($cy-$r2), [single]($r2*2), [single]($r2*2))

# ---- Cat-ear headphones (pink triangles + cyan rims) ----
$earPink = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 255, 79, 163))
$earPen  = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 25, 242, 255)), ([single]($size*0.008))
$ptsL = @(
    (New-Object System.Drawing.PointF ([single]($size*0.20), [single]($size*0.30))),
    (New-Object System.Drawing.PointF ([single]($size*0.31), [single]($size*0.06))),
    (New-Object System.Drawing.PointF ([single]($size*0.42), [single]($size*0.28)))
)
$g.FillPolygon($earPink, $ptsL); $g.DrawPolygon($earPen, $ptsL)
$ptsR = @(
    (New-Object System.Drawing.PointF ([single]($size*0.58), [single]($size*0.28))),
    (New-Object System.Drawing.PointF ([single]($size*0.69), [single]($size*0.06))),
    (New-Object System.Drawing.PointF ([single]($size*0.80), [single]($size*0.30)))
)
$g.FillPolygon($earPink, $ptsR); $g.DrawPolygon($earPen, $ptsR)

# ---- "A" monogram (magenta shadow + cyan asl) ----
try {
    $fontFam = New-Object System.Drawing.FontFamily('Arial Black')
    $fSize = [single]($size*0.52)
    $font = New-Object System.Drawing.Font($fontFam, $fSize, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
} catch {
    $font = New-Object System.Drawing.Font('Arial', [single]($size*0.52), [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
}
$sf = New-Object System.Drawing.StringFormat
$sf.Alignment = [System.Drawing.StringAlignment]::Center
$sf.LineAlignment = [System.Drawing.StringAlignment]::Center
$rectF = New-Object System.Drawing.RectangleF 0, 0, $size, $size

$shadowBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(220, 255, 42, 138))
$g.DrawString('A', $font, $shadowBrush, [single]($size*0.012), [single]($size*0.016), $sf)
$cyanBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 25, 242, 255))
$g.DrawString('A', $font, $cyanBrush, [single]0, [single]0, $sf)

$g.Dispose()
$bmp.Save($masterPng, [System.Drawing.Imaging.ImageFormat]::Png)

# ---- 2) Multi-size BMP -> ICO (csc.exe PNG-in-ICO ni qabul qilmaydi) ----
# Har bir o'lcham uchun: BITMAPINFOHEADER (biHeight = 2*sz) + BGRA (bottom-up) +
# AND mask (1bpp, 4-byte qator, bit=1 agar alpha=0).
$bmp2 = New-Object System.Drawing.Bitmap $masterPng
$sizes = @(256, 48, 32, 16)
$blocks = @{}
foreach ($sz in $sizes) {
    $dst = New-Object System.Drawing.Bitmap $sz, $sz, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $gg = [System.Drawing.Graphics]::FromImage($dst)
    $gg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $gg.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $gg.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $gg.DrawImage($bmp2, (New-Object System.Drawing.Rectangle 0, 0, $sz, $sz))
    $gg.Dispose()
    $rect = New-Object System.Drawing.Rectangle 0, 0, $sz, $sz
    $bd = $dst.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly,
                        [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $stride = [Math]::Abs($bd.Stride)
    $pxLen = $stride * $sz
    $srcBuf = New-Object byte[] $pxLen
    [System.Runtime.InteropServices.Marshal]::Copy($bd.Scan0, $srcBuf, 0, $pxLen)
    $dst.UnlockBits($bd)

    $xor = New-Object byte[] ($sz * $sz * 4)
    $rowBytes = [int][Math]::Ceiling($sz / 8.0)
    $rowPad   = ([int][Math]::Floor(($rowBytes + 3) / 4.0)) * 4
    $andMask  = New-Object byte[] ($rowPad * $sz)

    for ($y = 0; $y -lt $sz; $y++) {
        $dstRow = $sz - 1 - $y
        for ($x = 0; $x -lt $sz; $x++) {
            $si = $y * $stride + $x * 4
            $di = $dstRow * $sz * 4 + $x * 4
            $xor[$di]   = $srcBuf[$si]      # B
            $xor[$di+1] = $srcBuf[$si+1]    # G
            $xor[$di+2] = $srcBuf[$si+2]    # R
            $xor[$di+3] = $srcBuf[$si+3]    # A
            if ($srcBuf[$si+3] -eq 0) {
                $byteIdx = $dstRow * $rowPad + [int][Math]::Floor($x / 8)
                $bitIdx  = 7 - ($x % 8)
                $andMask[$byteIdx] = $andMask[$byteIdx] -bor (1 -shl $bitIdx)
            }
        }
    }
    $dst.Dispose()

    $bih = New-Object byte[] 40
    $bih[0] = 40
    ([BitConverter]::GetBytes([int32]$sz)).CopyTo($bih, 4)
    ([BitConverter]::GetBytes([int32]($sz * 2))).CopyTo($bih, 8)
    ([BitConverter]::GetBytes([uint16]1)).CopyTo($bih, 12)
    ([BitConverter]::GetBytes([uint16]32)).CopyTo($bih, 14)
    # biCompression=BI_RGB (0), qolgan maydonlar 0

    $blockMs = New-Object System.IO.MemoryStream
    $blockMs.Write($bih, 0, $bih.Length)
    $blockMs.Write($xor, 0, $xor.Length)
    $blockMs.Write($andMask, 0, $andMask.Length)
    $blocks[$sz] = $blockMs.ToArray()
    $blockMs.Dispose()
}
$bmp2.Dispose(); $bmp.Dispose()

$out = New-Object System.IO.MemoryStream
$bw = New-Object System.IO.BinaryWriter $out
# ICONDIR
$bw.Write([UInt16]0)                 # Reserved
$bw.Write([UInt16]1)                 # Type = icon
$bw.Write([UInt16]$sizes.Count)      # Count
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $sz = $sizes[$i]; $bytes = $blocks[$sz]
    $wByte = if ($sz -ge 256) { [byte]0 } else { [byte]$sz }
    $hByte = if ($sz -ge 256) { [byte]0 } else { [byte]$sz }
    $bw.Write($wByte); $bw.Write($hByte)
    $bw.Write([byte]0)               # colorCount (>=256=0 uchun)
    $bw.Write([byte]0)               # reserved
    $bw.Write([UInt16]1)             # planes
    $bw.Write([UInt16]32)            # bitCount (WORD, 2 bytes!) - ICO entry 16 byte bo'lishi uchun
    $bw.Write([UInt32]$bytes.Length)
    $bw.Write([UInt32]$offset)
    $offset += $bytes.Length
}
foreach ($sz in $sizes) { $bw.Write($blocks[$sz]) }
$bw.Flush()
$icoBytes = $out.ToArray()
[System.IO.File]::WriteAllBytes($icoPath, $icoBytes)
$bw.Dispose(); $out.Dispose()

Write-Host ("[OK] ICO: {0}  ({1} bytes)" -f $icoPath, $icoBytes.Length)
foreach ($sz in $sizes) { Write-Host ("      {0}x{0} BMP block = {1} bytes" -f $sz, $blocks[$sz].Length) }

Write-Host "[OK] ICO yaratildi: $icoPath ($((Get-Item $icoPath).Length) bytes)"
Write-Host "     Master PNG: $masterPng"
