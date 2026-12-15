@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" set "PATH=%CD%\.venv\Scripts;%PATH%"
set MADDIE_TEST_REAL=
python -B -m unittest discover -s tests -t . -v
if errorlevel 1 goto fim
choice /m "Rodar tambem o teste com o Qwen real"
if errorlevel 2 goto fim
set MADDIE_TEST_REAL=1
python -B -m unittest tests.test_real_ollama -v
:fim
pause
