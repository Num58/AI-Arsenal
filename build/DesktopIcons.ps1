# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName WindowsBase,PresentationCore
$assets = Join-Path $PSScriptRoot '../desktop_assets'
[xml]$vectors = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'icons.svg') -Raw
$map = @{
    add='plus'; all='layout-grid'; ai='bot'; role='bot'; folder='folder'; 'folder-light'='folder'; scan='database'
    document='list-checks'; history='list-checks'; project='server'; workflow='workflow'
    compare='panel-left'; task='check'; skill='code-xml'; bundle='package'; settings='settings'
    edit='pencil'; delete='trash-2'; copy='copy'; open='external-link'; search='search'
    close='x'; links='boxes'; back='arrow-left'; inbox='inbox'
}
function Number($shape,$name) { [double]$shape.GetAttribute($name) }
$pen = [Windows.Media.Pen]::new([Windows.Media.BrushConverter]::new().ConvertFromString('#425466'),1.75)
$pen.StartLineCap = $pen.EndLineCap = [Windows.Media.PenLineCap]::Round
$pen.LineJoin = [Windows.Media.PenLineJoin]::Round
$lightPen = $pen.Clone()
$lightPen.Brush = [Windows.Media.Brushes]::White
foreach ($edge in 16,20,24,28,32,36,40,48) {
    $folder = Join-Path $assets "dpi-$edge"
    New-Item -ItemType Directory -Path $folder -Force | Out-Null
    foreach ($key in $map.Keys) {
        $symbol = $vectors.svg.symbol | Where-Object id -eq $map[$key]
        $glyphPen = if ($key -eq 'folder-light') { $lightPen } else { $pen }
        $visual = [Windows.Media.DrawingVisual]::new()
        $drawing = $visual.RenderOpen()
        $drawing.PushTransform([Windows.Media.ScaleTransform]::new($edge/24,[double]$edge/24))
        foreach ($shape in $symbol.ChildNodes) {
            switch ($shape.LocalName) {
                'path' { $drawing.DrawGeometry($null,$glyphPen,[Windows.Media.Geometry]::Parse($shape.d)) }
                'rect' {
                    $rect = [Windows.Rect]::new((Number $shape 'x'),(Number $shape 'y'),(Number $shape 'width'),(Number $shape 'height'))
                    $radius = Number $shape 'rx'
                    $drawing.DrawRoundedRectangle($null,$pen,$rect,$radius,$radius)
                }
                { $_ -in 'circle','ellipse' } {
                    $center = [Windows.Point]::new((Number $shape 'cx'),(Number $shape 'cy'))
                    if ($_ -eq 'circle') { $rx = $ry = Number $shape 'r' } else { $rx=Number $shape 'rx'; $ry=Number $shape 'ry' }
                    $drawing.DrawEllipse($null,$pen,$center,$rx,$ry)
                }
                'polyline' { $drawing.DrawGeometry($null,$pen,[Windows.Media.Geometry]::Parse('M' + $shape.points)) }
                'line' {
                    $drawing.DrawLine($pen,[Windows.Point]::new((Number $shape 'x1'),(Number $shape 'y1')),
                        [Windows.Point]::new((Number $shape 'x2'),(Number $shape 'y2')))
                }
            }
        }
        $drawing.Close()
        $image = [Windows.Media.Imaging.RenderTargetBitmap]::new($edge,$edge,96,96,[Windows.Media.PixelFormats]::Pbgra32)
        $image.Render($visual)
        $encoder = [Windows.Media.Imaging.PngBitmapEncoder]::new()
        $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($image))
        $file = [IO.File]::Create((Join-Path $folder "$key.png"))
        try { $encoder.Save($file) } finally { $file.Dispose() }
    }
}
