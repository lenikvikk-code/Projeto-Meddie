@echo off
setlocal
cd /d "%~dp0"
rem Cria o "qwen3.5-texto:4b": os mesmos pesos do qwen3.5:4b, sem o projetor de imagem.
rem Medido em 21/11/2026: respostas identicas, 0,24 GB a menos de RAM, carga mais rapida.
rem Nao baixa nada novo: reaproveita o arquivo do qwen3.5:4b ja instalado.

where ollama >nul 2>nul
if errorlevel 1 (
    echo [Meddie] Comando 'ollama' nao encontrado. Instale o Ollama primeiro.
    pause
    exit /b 1
)

ollama show qwen3.5:4b --modelfile >nul 2>nul
if errorlevel 1 (
    echo [Meddie] O qwen3.5:4b nao esta instalado. Baixando ^(cerca de 3,3 GB^)...
    ollama pull qwen3.5:4b
    if errorlevel 1 (
        echo [Meddie] Falha ao baixar o qwen3.5:4b.
        pause
        exit /b 1
    )
)

set "MF=%TEMP%\meddie_Modelfile_texto"
powershell -NoProfile -Command ^
  "$from = (ollama show qwen3.5:4b --modelfile | Select-String '^FROM ' | Select-Object -First 1).Line;" ^
  "if (-not $from) { exit 1 };" ^
  "Set-Content -Encoding ascii -Path $env:MF -Value @($from, 'RENDERER qwen3.5', 'PARSER qwen3.5', 'PARAMETER temperature 1', 'PARAMETER top_k 20', 'PARAMETER top_p 0.95', 'PARAMETER presence_penalty 1.5')"
if errorlevel 1 (
    echo [Meddie] Nao consegui ler o arquivo do modelo qwen3.5:4b.
    pause
    exit /b 1
)

ollama create qwen3.5-texto:4b -f "%MF%"
if errorlevel 1 (
    echo [Meddie] Falha ao criar o modelo.
    pause
    exit /b 1
)
del "%MF%" >nul 2>nul
echo.
echo [Meddie] Pronto: modelo qwen3.5-texto:4b criado.
pause
endlocal
