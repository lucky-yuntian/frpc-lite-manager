param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
)

Add-Type -AssemblyName System.Drawing

function New-RoundedRectPath {
    param(
        [float]$X,
        [float]$Y,
        [float]$Width,
        [float]$Height,
        [float]$Radius
    )

    $path = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $diameter = $Radius * 2
    $path.AddArc($X, $Y, $diameter, $diameter, 180, 90)
    $path.AddArc($X + $Width - $diameter, $Y, $diameter, $diameter, 270, 90)
    $path.AddArc($X + $Width - $diameter, $Y + $Height - $diameter, $diameter, $diameter, 0, 90)
    $path.AddArc($X, $Y + $Height - $diameter, $diameter, $diameter, 90, 90)
    $path.CloseFigure()
    return $path
}

function New-IconBitmap {
    param([int]$Size)

    $bitmap = [System.Drawing.Bitmap]::new($Size, $Size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $graphics.Clear([System.Drawing.Color]::Transparent)

    $scale = $Size / 256.0
    $outer = [System.Drawing.RectangleF]::new(13 * $scale, 13 * $scale, 230 * $scale, 230 * $scale)
    $shadow = New-RoundedRectPath ($outer.X + 2 * $scale) ($outer.Y + 4 * $scale) $outer.Width $outer.Height (42 * $scale)
    $shadowBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(38, 49, 91, 140))
    $graphics.FillPath($shadowBrush, $shadow)

    $card = New-RoundedRectPath $outer.X $outer.Y $outer.Width $outer.Height (42 * $scale)
    $gradient = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        $outer,
        [System.Drawing.Color]::FromArgb(255, 252, 254, 255),
        [System.Drawing.Color]::FromArgb(255, 231, 239, 255),
        [System.Drawing.Drawing2D.LinearGradientMode]::ForwardDiagonal
    )
    $graphics.FillPath($gradient, $card)
    $graphics.DrawPath([System.Drawing.Pen]::new([System.Drawing.Color]::FromArgb(255, 219, 229, 245), [Math]::Max(1, 2 * $scale)), $card)

    $cloud = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $cloud.StartFigure()
    $cloud.AddBezier(
        [single](57 * $scale), [single](142 * $scale),
        [single](57 * $scale), [single](118 * $scale),
        [single](82 * $scale), [single](110 * $scale),
        [single](101 * $scale), [single](113 * $scale)
    )
    $cloud.AddBezier(
        [single](101 * $scale), [single](113 * $scale),
        [single](109 * $scale), [single](76 * $scale),
        [single](162 * $scale), [single](70 * $scale),
        [single](180 * $scale), [single](110 * $scale)
    )
    $cloud.AddBezier(
        [single](180 * $scale), [single](110 * $scale),
        [single](209 * $scale), [single](108 * $scale),
        [single](229 * $scale), [single](126 * $scale),
        [single](229 * $scale), [single](148 * $scale)
    )
    $cloud.AddBezier(
        [single](229 * $scale), [single](148 * $scale),
        [single](229 * $scale), [single](170 * $scale),
        [single](210 * $scale), [single](183 * $scale),
        [single](190 * $scale), [single](183 * $scale)
    )
    $cloud.AddLine([single](190 * $scale), [single](183 * $scale), [single](84 * $scale), [single](183 * $scale))
    $cloud.AddBezier(
        [single](84 * $scale), [single](183 * $scale),
        [single](68 * $scale), [single](183 * $scale),
        [single](57 * $scale), [single](168 * $scale),
        [single](57 * $scale), [single](142 * $scale)
    )

    $blue = [System.Drawing.Color]::FromArgb(255, 36, 119, 246)
    $cloudPen = [System.Drawing.Pen]::new($blue, [Math]::Max(3, 11 * $scale))
    $cloudPen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
    $cloudPen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $cloudPen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
    $graphics.DrawPath($cloudPen, $cloud)

    $fontSize = [Math]::Max(9, 43 * $scale)
    $font = [System.Drawing.Font]::new('Segoe UI', $fontSize, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $textBrush = [System.Drawing.SolidBrush]::new($blue)
    $format = [System.Drawing.StringFormat]::new()
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    $graphics.DrawString('FRP', $font, $textBrush, [System.Drawing.RectangleF]::new(0, 121 * $scale, $Size, 62 * $scale), $format)

    $graphics.Dispose()
    return $bitmap
}

function Save-Png {
    param([string]$Path, [int]$Size)

    $bitmap = New-IconBitmap $Size
    $bitmap.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
}

function Get-PngBytes {
    param([int]$Size)

    $bitmap = New-IconBitmap $Size
    $stream = [System.IO.MemoryStream]::new()
    $bitmap.Save($stream, [System.Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
    return $stream.ToArray()
}

function Save-Ico {
    param([string]$Path)

    $sizes = @(16, 24, 32, 48, 64, 128, 256)
    $images = @()
    foreach ($size in $sizes) {
        $images += ,@{ Size = $size; Bytes = Get-PngBytes $size }
    }

    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write)
    $writer = [System.IO.BinaryWriter]::new($stream)
    $writer.Write([UInt16]0)
    $writer.Write([UInt16]1)
    $writer.Write([UInt16]$images.Count)
    $offset = 6 + (16 * $images.Count)

    foreach ($image in $images) {
        $entrySize = if ($image.Size -eq 256) { 0 } else { $image.Size }
        $writer.Write([byte]$entrySize)
        $writer.Write([byte]$entrySize)
        $writer.Write([byte]0)
        $writer.Write([byte]0)
        $writer.Write([UInt16]1)
        $writer.Write([UInt16]32)
        $writer.Write([UInt32]$image.Bytes.Length)
        $writer.Write([UInt32]$offset)
        $offset += $image.Bytes.Length
    }

    foreach ($image in $images) {
        $writer.Write([byte[]]$image.Bytes)
    }

    $writer.Dispose()
    $stream.Dispose()
}

$staticDir = Join-Path $Root 'static'
$assetDir = Join-Path $Root 'desktop\FrpcServiceConsole\Assets'
New-Item -ItemType Directory -Force -Path $staticDir, $assetDir | Out-Null

Save-Png (Join-Path $staticDir 'favicon.png') 256
Save-Ico (Join-Path $staticDir 'favicon.ico')
Save-Png (Join-Path $assetDir 'frp.png') 256
Save-Ico (Join-Path $assetDir 'frp.ico')
