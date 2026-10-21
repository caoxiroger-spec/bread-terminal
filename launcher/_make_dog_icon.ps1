Add-Type -AssemblyName System.Drawing

$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$srcPath = Join-Path $dir 'dog.jpg'
if (-not (Test-Path $srcPath)) { throw 'launcher\dog.jpg not found' }

$src = [System.Drawing.Image]::FromFile($srcPath)

# 居中裁剪为正方形,避免拉伸变形
$side = [Math]::Min($src.Width, $src.Height)
$cropX = [Math]::Floor(($src.Width - $side) / 2)
$cropY = [Math]::Floor(($src.Height - $side) / 2)

$square = New-Object System.Drawing.Bitmap($side, $side, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$g = [System.Drawing.Graphics]::FromImage($square)
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.DrawImage($src, (New-Object System.Drawing.Rectangle(0, 0, $side, $side)),
    (New-Object System.Drawing.Rectangle($cropX, $cropY, $side, $side)),
    [System.Drawing.GraphicsUnit]::Pixel)
$g.Dispose()
$src.Dispose()

$sizes = @(256, 128, 64, 48, 32, 16)
$images = @()

foreach ($s in $sizes) {
    $bmp = New-Object System.Drawing.Bitmap($s, $s, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.DrawImage($square, 0, 0, $s, $s)
    $g.Dispose()
    
    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $ms.Position = 0
    $data = $ms.ToArray()
    $ms.Dispose()
    $bmp.Dispose()
    
    $images += ,$data
}

# 同时保存正方形预览图 dog.png(供 IDE 预览)
$square.Save((Join-Path $dir 'dog.png'), [System.Drawing.Imaging.ImageFormat]::Png)
$square.Dispose()

$icoPath = Join-Path $dir 'dog.ico'
$fs = [System.IO.File]::Create($icoPath)

# ICONDIR
$fs.WriteByte(0)
$fs.WriteByte(0)
$fs.WriteByte(1)
$fs.WriteByte(0)
$fs.WriteByte([byte]($images.Length % 256))
$fs.WriteByte([byte]($images.Length / 256))

$headerSize = 6 + 16 * $images.Length
$offset = $headerSize

for ($i = 0; $i -lt $images.Length; $i++) {
    $w = $sizes[$i]
    $h = $w
    $len = $images[$i].Length
    
    $fs.WriteByte([byte](($w -band 0xFF)))
    $fs.WriteByte([byte](($h -band 0xFF)))
    $fs.WriteByte(0)
    $fs.WriteByte(0)
    $fs.WriteByte(1); $fs.WriteByte(0)
    $fs.WriteByte(32); $fs.WriteByte(0)
    
    $fs.WriteByte([byte]($len -band 0xFF))
    $fs.WriteByte([byte](($len -shr 8) -band 0xFF))
    $fs.WriteByte([byte](($len -shr 16) -band 0xFF))
    $fs.WriteByte([byte](($len -shr 24) -band 0xFF))
    
    $fs.WriteByte([byte]($offset -band 0xFF))
    $fs.WriteByte([byte](($offset -shr 8) -band 0xFF))
    $fs.WriteByte([byte](($offset -shr 16) -band 0xFF))
    $fs.WriteByte([byte](($offset -shr 24) -band 0xFF))
    
    $offset += $len
}

foreach ($data in $images) {
    $fs.Write($data, 0, $data.Length)
}

$fs.Close()

Write-Host "saved dog.ico from original photo: $icoPath"
