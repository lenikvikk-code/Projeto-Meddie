@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo Meddie 0.4.5 - instalacao opcional com acesso a internet.
echo V  Voz e efeitos visuais. Baixa os modelos de voz locais.
echo M  Servidor MCP. Nao inicia agentes nem envia mensagens.
echo T  Todos, incluindo PDF e diagnosticos. Baixa os modelos de voz.
echo S  Sair sem alterar nada.
choice /C VMTS /N /M "Escolha V, M, T ou S: "
if errorlevel 4 exit /b 0
if errorlevel 3 goto todos
if errorlevel 2 goto mcp
if errorlevel 1 goto voz
exit /b 1

:todos
set "perfil=opcionais"
goto ambiente
:mcp
set "perfil=mcp"
goto ambiente
:voz
set "perfil=voz"

:ambiente
set "versao=(3,12) <= sys.version_info[:2] <= (3,13) and sys.maxsize > 2**32"
if /i "%perfil%"=="mcp" set "versao=sys.version_info >= (3,11)"
set "exe=.venv\Scripts\python.exe"
if exist "%exe%" goto conferir
if exist ".venv" (
    echo [Meddie] A .venv local esta incompleta ou pertence a outro sistema.
    goto falha
)
set "criador=python.exe"
where py.exe >nul 2>nul
if errorlevel 1 goto criar
py -3.13 -V >nul 2>nul
if not errorlevel 1 (
    set "criador=py -3.13"
    goto criar
)
py -3.12 -V >nul 2>nul
if not errorlevel 1 set "criador=py -3.12"

:criar
%criador% -c "import sys, tkinter; sys.exit(0 if %versao% else 1)"
if errorlevel 1 goto versao
%criador% -m venv .venv
if errorlevel 1 goto falha

:conferir
"%exe%" -c "import sys, tkinter; sys.exit(0 if sys.prefix != sys.base_prefix and %versao% else 1)"
if errorlevel 1 goto versao
"%exe%" -m pip --require-virtualenv install -r "requirements-%perfil%.txt"
if errorlevel 1 goto falha
"%exe%" -m pip check
if errorlevel 1 goto falha
if /i "%perfil%"=="mcp" goto pronto
"%exe%" instalar_modelos.py
if errorlevel 1 goto falha
:pronto
echo [Meddie] Instalacao concluida. Use iniciar_maddie.bat.
pause
exit /b 0
:versao
echo [Meddie] Use Python 3.12 ou 3.13 de 64 bits com Tkinter. So MCP aceita 3.11+.
:falha
echo [Meddie] Opcionais incompletos. Consulte LICENCAS.md para recuperar.
pause
exit /b 1
