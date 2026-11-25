@echo off
chcp 65001 >nul
rem Medicoes da 0.4.1 (cerca de 60 a 80 min). Rode NA TOMADA e com a Meddie FECHADA.
rem Tudo e sintetico: nao le conversas nem a memoria permanente.
cd /d "%~dp0"
echo [1/5] Tempos da 0.4.0 (antes)
python avaliacao\medir_tempos.py --codigo "..\Testes\maddie 0.4.0" --rotulo v040_tomada || goto erro
echo [2/5] Tempos da 0.4.1 (depois)
python avaliacao\medir_tempos.py --rotulo v041_tomada || goto erro
echo [3/5] Bateria K com a persona atual
python avaliacao\avaliar_conversa.py --rep 3 --rotulo persona_atual || goto erro
echo [4/5] Bateria K com a persona curta
python avaliacao\avaliar_conversa.py --rep 3 --persona persona_curta.md --rotulo persona_curta || goto erro
echo [5/5] Caso J (resumo do que foi esquecido), validacao pendente desde a 0.4.0
python avaliacao\avaliar.py --casos J --rep 3 --rotulo v041_resumo_J || goto erro
echo.
echo Pronto. Resultados em avaliacao\resultados\
pause
exit /b 0
:erro
echo Falhou: veja a mensagem acima.
pause
exit /b 1
