@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if not errorlevel 1 goto :using_py
where python.exe >nul 2>nul
if not errorlevel 1 goto :using_python
echo Python 3.10+ fehlt. Installiere Python von https://www.python.org/downloads/
pause
exit /b 1

:using_py
py -3 build.py
set "RESULT=%ERRORLEVEL%"
goto :finished

:using_python
python build.py
set "RESULT=%ERRORLEVEL%"

:finished
echo.
if "%RESULT%"=="0" (
  echo BUILD ERFOLGREICH. Die BIN-Dateien liegen im Ordner dist.
) else (
  echo BUILD FEHLER. Bitte die Ausgabe und logs\build.log sichern.
)
pause
exit /b %RESULT%
