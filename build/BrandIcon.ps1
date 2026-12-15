# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
param([string]$OutputDirectory = (Join-Path $PSScriptRoot '..\desktop_assets'))
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
function Color([string]$hex) { [Drawing.ColorTranslator]::FromHtml("#$hex") }
function Points([float[]]$xy) {
    $p = for ($i=0; $i -lt $xy.Count; $i+=2) { [Drawing.PointF]::new($xy[$i], $xy[$i+1]) }
    ,([Drawing.PointF[]]$p)
}
function Fill($hex,[float[]]$xy) {
    $b=[Drawing.SolidBrush]::new((Color $hex))
    try { $g.FillPolygon($b,(Points $xy)) } finally { $b.Dispose() }
}
function Stroke($hex,[float]$width,[float[]]$xy) {
    $p=[Drawing.Pen]::new((Color $hex),$width)
    $p.LineJoin=[Drawing.Drawing2D.LineJoin]::Round
    $p.StartCap=$p.EndCap=[Drawing.Drawing2D.LineCap]::Round
    try { $g.DrawLines($p,(Points $xy)) } finally { $p.Dispose() }
}
function Circle($hex,[float]$x,[float]$y,[float]$radius) {
    $b=[Drawing.SolidBrush]::new((Color $hex))
    try { $g.FillEllipse($b,[float]($x-$radius),[float]($y-$radius),[float](2*$radius),[float](2*$radius)) }
    finally { $b.Dispose() }
}
function Render([int]$size) {
    $bmp=[Drawing.Bitmap]::new($size,$size,[Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g=[Drawing.Graphics]::FromImage($bmp)
    try {
        $g.SmoothingMode=[Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $g.ScaleTransform($size/256.0,$size/256.0)
        $frame=@(52,9,204,9,247,52,247,204,204,247,52,247,9,204,9,52)
        $surface=[Drawing.Drawing2D.LinearGradientBrush]::new([Drawing.RectangleF]::new(0,0,256,256),(Color '184641'),(Color '102426'),45)
        try { $g.FillPolygon($surface,(Points $frame)) } finally { $surface.Dispose() }
        Stroke '518879' 4 ($frame+@(52,9))
        if ($size -ge 32) {
            Stroke '34685D' 2 @(68,26,188,26,230,68,230,188,188,230,68,230,26,188,26,68,68,26)
            Stroke '538B7A' 2.8 @(35,86,35,70,67,38,86,38)
            Stroke '538B7A' 2.8 @(221,170,221,186,189,218,170,218)
        }
        Fill '7DCDC0' @(47,89,84,84,120,104,120,196,85,178,47,183)
        Fill 'D9F7E8' @(136,104,172,84,209,89,209,183,171,178,136,196)
        Fill '2C7269' @(47,174,84,168,120,187,120,196,85,178,47,183)
        Fill '7DC1AD' @(136,187,171,168,209,174,209,183,171,178,136,196)
        if ($size -ge 28) {
            Stroke '235F5A' 5 @(67,117,83,115,101,126)
            Stroke '235F5A' 5 @(67,137,83,135,101,146)
            Stroke '235F5A' 5 @(155,126,173,115,189,117)
            Stroke '235F5A' 5 @(155,146,173,135,189,137)
        }
        Fill 'FFE18A' @(128,43,145,65,128,87,111,65)
        if ($size -ge 32) {
            Fill 'FFF1B4' @(128,43,145,65,128,65,111,65)
            Circle 'E9CA72' 128 212 3
        }
    } finally { $g.Dispose() }
    ,$bmp
}
function ToDib([Drawing.Bitmap]$bitmap) {
    $size=$bitmap.Width
    $buffer=[IO.MemoryStream]::new()
    $writer=[IO.BinaryWriter]::new($buffer)
    $mask=[int]([Math]::Ceiling($size/32.0)*4*$size)
    try {
        $writer.Write([int]40); $writer.Write($size); $writer.Write([int](2*$size))
        $writer.Write([uint16]1); $writer.Write([uint16]32)
        $writer.Write([int]0); $writer.Write([int](4*$size*$size))
        1..4 | ForEach-Object { $writer.Write([int]0) }
        for ($y=$size-1;$y -ge 0;$y--) {
            for ($x=0;$x -lt $size;$x++) { $writer.Write($bitmap.GetPixel($x,$y).ToArgb()) }
        }
        for ($y=$size-1;$y -ge 0;$y--) {
            $row=[byte[]]::new($mask/$size)
            for ($x=0;$x -lt $size;$x++) {
                if ($bitmap.GetPixel($x,$y).A -eq 0) {
                    $i=[int][Math]::Floor($x/8)
                    $row[$i]=$row[$i] -bor (128 -shr ($x%8))
                }
            }
            $writer.Write($row)
        }
        ,$buffer.ToArray()
    } finally { $writer.Dispose(); $buffer.Dispose() }
}
$sizes=@(16,20,24,32,40,48,64,96,128,256)
$images=[Collections.Generic.List[byte[]]]::new()
foreach ($size in $sizes) {
    $bitmap=Render $size
    try {
        $images.Add((ToDib $bitmap))
        if ($size -eq 256) { $bitmap.Save((Join-Path $OutputDirectory 'arsenal.png'),[Drawing.Imaging.ImageFormat]::Png) }
        if ($size -eq 24) { $bitmap.Save((Join-Path $OutputDirectory 'brand.png'),[Drawing.Imaging.ImageFormat]::Png) }
    } finally { $bitmap.Dispose() }
}
$writer=[IO.BinaryWriter]::new([IO.File]::Create((Join-Path $OutputDirectory 'arsenal.ico')))
try {
    $writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]$sizes.Count)
    $offset=6+16*$sizes.Count
    for ($i=0;$i -lt $sizes.Count;$i++) {
        $edge=[byte]($sizes[$i] % 256)
        $writer.Write($edge); $writer.Write($edge); $writer.Write([uint16]0)
        $writer.Write([uint16]1); $writer.Write([uint16]32)
        $writer.Write([int]$images[$i].Length); $writer.Write([int]$offset)
        $offset+=$images[$i].Length
    }
    foreach ($bytes in $images) { $writer.Write($bytes) }
} finally { $writer.Dispose() }
