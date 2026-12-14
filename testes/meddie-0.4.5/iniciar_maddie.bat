@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" set "PATH=%CD%\.venv\Scripts;%PATH%"
rem O chat tambem funciona sem instalar os opcionais.
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "main.py"
    exit /b
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "main.py"
    exit /b
)
where pythonw.exe >nul 2>nul
if not errorlevel 1 (
    start "" pythonw.exe "main.py"
    exit /b
)
where py.exe >nul 2>nul
if not errorlevel 1 (
    py -3 main.py
    exit /b
)
where python.exe >nul 2>nul
if not errorlevel 1 (
    python.exe main.py
    exit /b
)
echo [Meddie] Instale o Python com Tkinter. Consulte LICENCAS.md.
pause
exit /b 1
