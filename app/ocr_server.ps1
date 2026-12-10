# Autopilot's text reader that stays running: Windows' built-in OCR.
# Reads one base64 image (BMP or PNG) per line on stdin; prints its text, then a line <<END-OF-TEXT>>.
# Everything stays in memory; nothing is saved.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } |
    Select-Object -First 1
function Await($op, [Type]$type) {
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $null = $t.Wait(-1); $t.Result }
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$out = [Console]::Out
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    try {
        $bytes = [Convert]::FromBase64String($line.Trim())
        $ms = New-Object System.IO.MemoryStream(, $bytes)
        $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms)
        $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
        if ($dec.PixelWidth -gt $max -or $dec.PixelHeight -gt $max) {
            $s = [Math]::Min($max / $dec.PixelWidth, $max / $dec.PixelHeight)
            $tf = New-Object Windows.Graphics.Imaging.BitmapTransform
            $tf.ScaledWidth = [uint32]($dec.PixelWidth * $s); $tf.ScaledHeight = [uint32]($dec.PixelHeight * $s)
            $bmp = Await ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
                [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $tf,
                [Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation,
                [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
        } else {
            $bmp = Await ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
                [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
        }
        $res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        foreach ($l in $res.Lines) { $out.WriteLine($l.Text) }
    } catch { }
    $out.WriteLine('<<END-OF-TEXT>>')
    $out.Flush()
}
