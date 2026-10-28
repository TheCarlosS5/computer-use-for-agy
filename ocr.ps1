# OCR con Windows.Media.Ocr (nativo, sin dependencias). Lo usa server.py (ocr, click_text, ui_elements).
# Salida JSON por imagen: {"lines":[{"t":texto,"x":..,"y":..,"w":..,"h":..,"words":[[texto,x,y,w,h],...]}]}
# Coordenadas en pixeles de la imagen recibida.
#   ocr.ps1 -Path img.png     una imagen y sale
#   ocr.ps1 -Loop             worker persistente: lee una ruta por linea de stdin, responde una linea JSON
param([string]$Path = '', [switch]$Loop)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]

function Await($op, [Type]$type) {
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    [void]$t.Wait(-1)
    return $t.Result
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) { throw 'no hay motor OCR para los idiomas del usuario' }

function Read-Image([string]$p) {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    $lines = @()
    foreach ($l in $res.Lines) {
        $words = @(); $x0 = 1e9; $y0 = 1e9; $x1 = 0; $y1 = 0
        foreach ($w in $l.Words) {
            $r = $w.BoundingRect
            $words += , @($w.Text, [int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height)
            $x0 = [Math]::Min($x0, $r.X); $y0 = [Math]::Min($y0, $r.Y)
            $x1 = [Math]::Max($x1, $r.X + $r.Width); $y1 = [Math]::Max($y1, $r.Y + $r.Height)
        }
        if ($words.Count -eq 0) { continue }
        $lines += , @{ t = $l.Text; x = [int]$x0; y = [int]$y0; w = [int]($x1 - $x0); h = [int]($y1 - $y0); words = $words }
    }
    $stream.Dispose()
    return (@{ lines = $lines } | ConvertTo-Json -Compress -Depth 6)
}

if ($Loop) {
    [Console]::Out.WriteLine('{"ready":true}')
    while ($null -ne ($line = [Console]::In.ReadLine())) {
        try { $out = Read-Image $line.Trim() }
        catch { $out = (@{ error = "$_" } | ConvertTo-Json -Compress) }
        [Console]::Out.WriteLine($out)
        [Console]::Out.Flush()
    }
} else {
    Read-Image $Path
}
