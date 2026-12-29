# OCR incluido en Windows 10/11 (no instala nada). Lee cada PNG de -Dir y deja el texto en <archivo>.png.txt
param([string]$Dir)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
[void][Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
[void][Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Wait-Op($o,$t){$k=$m.MakeGenericMethod($t).Invoke($null,@($o));$k.Wait();$k.Result}
$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language 'es-ES'))
foreach($f in Get-ChildItem -LiteralPath $Dir -Filter *.png){
 $o=$f.FullName+'.txt'; if(Test-Path -LiteralPath $o){continue}
 $sf=Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($f.FullName)) ([Windows.Storage.StorageFile])
 $st=Wait-Op ($sf.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
 $d=Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($st)) ([Windows.Graphics.Imaging.BitmapDecoder])
 $b=Wait-Op ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
 $r=Wait-Op ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
 # reagrupa palabras en renglones por altura
 $w=@($r.Lines|%{$_.Words}|%{[pscustomobject]@{y=$_.BoundingRect.Y+$_.BoundingRect.Height/2;x=$_.BoundingRect.X;t=$_.Text}}|sort y)
 $out=New-Object Text.StringBuilder;$row=@();$y0=-99
 foreach($q in $w){ if($q.y-$y0 -gt 20 -and $row.Count){[void]$out.AppendLine((($row|sort x|%{$_.t}) -join ' '));$row=@();$y0=$q.y}; if(-not $row.Count){$y0=$q.y}; $row+=$q}
 if($row.Count){[void]$out.AppendLine((($row|sort x|%{$_.t}) -join ' '))}
 [IO.File]::WriteAllText($o,$out.ToString()); $st.Dispose()
}
