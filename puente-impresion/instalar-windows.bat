@echo off
rem Deja el programa que imprime abriendose solo al iniciar sesion en Windows.
rem Se ejecuta con doble clic. Sin tildes a proposito: segun la consola saldrian mal.
setlocal
title Impresion de MenuFlow
cd /d "%~dp0"

rem "py" viene con el Python de python.org. A "python" se le hace una prueba:
rem en Windows sin Python existe uno falso que solo abre la tienda.
set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo.
  echo Falta Python en este computador.
  echo Instalelo desde https://www.python.org/downloads/ y vuelva a abrir este archivo.
  echo.
  pause
  exit /b 1
)

rem Se copia a una carpeta fija: asi se puede borrar lo descargado.
set "DESTINO=%LOCALAPPDATA%\MenuFlow-Impresion"
if not exist "%DESTINO%" mkdir "%DESTINO%"
copy /y "puente_impresion.py" "%DESTINO%\" >nul || goto :fallo
if exist "servidor.txt" copy /y "servidor.txt" "%DESTINO%\" >nul

%PY% "%DESTINO%\puente_impresion.py" --solo-conectar
if errorlevel 1 goto :fallo

rem pythonw es Python sin ventana negra.
set "PYW="
for /f "delims=" %%P in ('%PY% -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"') do set "PYW=%%P"
if not exist "%PYW%" goto :fallo

rem Primero el Programador de tareas: si el programa se cae, lo vuelve a abrir.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $a=New-ScheduledTaskAction -Execute $env:PYW -Argument ('\"'+$env:DESTINO+'\puente_impresion.py\"'); $t=New-ScheduledTaskTrigger -AtLogOn -User ($env:USERDOMAIN+'\'+$env:USERNAME); $s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero); Register-ScheduledTask -TaskName 'MenuFlow Impresion' -Action $a -Trigger $t -Settings $s -Force | Out-Null; Start-ScheduledTask -TaskName 'MenuFlow Impresion'; exit 0 } catch { exit 1 }"
if not errorlevel 1 goto :listo

rem Sin permiso de administrador Windows puede negar la tarea. La carpeta de
rem Inicio no pide permiso: tambien lo abre solo, aunque no lo revive si se cae.
set "INICIO=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\MenuFlow Impresion.bat"
> "%INICIO%" echo @start "" "%PYW%" "%DESTINO%\puente_impresion.py"
if errorlevel 1 goto :fallo
start "" "%PYW%" "%DESTINO%\puente_impresion.py"

:listo
echo.
echo Listo. Este computador ya imprime, y lo seguira haciendo cada vez que inicie sesion.
echo Ahora agregue las impresoras en MenuFlow: Ajustes, Impresoras.
echo.
pause
exit /b 0

:fallo
echo.
echo No se pudo terminar. Lo que paso esta escrito arriba.
echo.
pause
exit /b 1
