# Programa el resumen semanal: lunes 8:00. NO se activa solo; hay que ejecutarlo una vez.
#   Activar:  powershell -ExecutionPolicy Bypass -File programar_semanal.ps1
#   Quitar :  powershell -ExecutionPolicy Bypass -File programar_semanal.ps1 -Quitar
# Si la PC estaba apagada, corre al volver a encenderla e iniciar sesion.
# Errores: data\historial_oficial\semanal\registro.log y tarea.log
param([switch]$Quitar, [switch]$SoloVer)
$ErrorActionPreference = 'Stop'
$nombre = 'PREDICTOR AI - resumen semanal'
if ($Quitar) { Unregister-ScheduledTask -TaskName $nombre -Confirm:$false; Write-Output "Tarea quitada: $nombre"; return }
$raiz = $PSScriptRoot
$log = Join-Path $raiz 'data\historial_oficial\semanal\tarea.log'
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
$orden = '/c "set SIN_PAUSA=1&& call "{0}\iniciar.bat" semanal >> "{1}" 2>&1"' -f $raiz, $log
$accion = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $orden -WorkingDirectory $raiz
$cuando = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At '08:00'
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 30)
if ($SoloVer) { $accion | Format-List Execute, Arguments, WorkingDirectory; $cuando | Format-List StartBoundary, DaysOfWeek; $opciones | Format-List StartWhenAvailable, RestartCount, RestartInterval; return }
Register-ScheduledTask -TaskName $nombre -Action $accion -Trigger $cuando -Settings $opciones -Description 'Actualiza las fuentes y escribe el resumen semanal de pantallas interactivas en Word y Excel.' | Out-Null
Write-Output "Tarea activada: $nombre (lunes 8:00)"
