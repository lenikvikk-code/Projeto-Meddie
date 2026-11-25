# Meddie no celular · Fase 0 (medição no Galaxy S23, 8 GB)

Objetivo: medir, antes de escrever o app, se o `qwen3.5:4b` (o mesmo arquivo do notebook, Q4_K_M, 2,47 GB) roda bem no S23.

## Passo a passo (~30 min, sendo ~15 a 20 de medição)

1. **Instalar o Termux** pelo F-Droid ou pelo GitHub (github.com/termux/termux-app/releases). A versão da Play Store está desatualizada.
   Opcional: **Termux:API** (mesma origem) e depois `pkg install termux-api`. Serve para registrar bateria e temperatura.
2. No Termux: `termux-setup-storage` (aceitar a permissão).
3. Ligar o celular no PC pelo USB (modo "Transferir arquivos") e copiar a pasta `fase0` inteira para **Download**, renomeando-a para `meddie-fase0`.
4. Celular: bateria acima de 60%, **fora da tomada**, outros apps fechados.
   Configurações > Bateria > Limites de uso em segundo plano: colocar o Termux em "Apps nunca em suspensão".
5. No Termux: `bash /sdcard/Download/meddie-fase0/medir.sh`
   Deixe a tela ligada com o Termux aberto até aparecer "pronto".
6. Copie a pasta `resultados_...` (fica dentro de `Download/meddie-fase0`) de volta para esta pasta no PC e me avise.

## O que é medido

| Bloco | Mede | Por que importa |
|---|---|---|
| A | Leitura do prompt e escrita (tok/s) com 4, 6 e 8 threads | Velocidade base. Notebook: ~45 lendo, 6,4 escrevendo (na tomada) |
| B | Carga do modelo e persona a frio (~950 tok) | No notebook a persona custa ~20 s por abertura |
| C | Reabrir com a persona salva em disco | Se funcionar, a abertura fica em ~1 s, coisa que o Ollama não permite |
| D | 6 respostas seguidas | Queda de velocidade por calor e consumo de bateria |

Critério combinado: **escrita ≥ 5 tok/s sustentada no bloco D** → segue com o 4B no app. Abaixo disso, testar o 2B (precisa baixar, ~1,5 GB) ou rever.
