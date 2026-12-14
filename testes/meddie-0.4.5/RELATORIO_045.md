# Meddie I.A. 0.4.5 · relatório de validação

**14 de dezembro de 2026 · Acer Aspire A515-45 · versão local para avaliação de Lenik**

A nova pasta funciona independentemente da 0.4.4. A entrega inclui o chat, o modo voz e três candidatas à voz da personagem. A homologação com a voz de Lenik, o microfone e os alto-falantes reais continua pendente. Não houve envio de conversa a provedores, publicação ou troca da instalação principal.

## Leitura dos resultados

- A janela abriu antes do modelo. A partida fria ainda é o principal gargalo. Em uma abertura completa com a janela, o motor só ficou pronto após 27,22 s. O ganho perceptível vem de poder digitar enquanto isso e reutilizar o motor entre os pedidos.
- Na conversa com o Qwen real, o ritmo de geração na segunda série atingiu 5,27 tokens/s. A mediana até o primeiro token ficou em 2,65 s, acima da meta de 1,5 s. Não há ganho geral de latência comprovado sobre a 0.4.4.
- A hora e a operação 18 × 7 dispensaram o Qwen no chat. O ciclo até a interface pronta para novo envio levou 46 e 45 ms, respectivamente. O roteador depende de a transcrição reconhecer a frase.
- A primeira frase pode ser sintetizada enquanto o Qwen ainda escreve. Um ensaio com voz sintética mostrou essa sobreposição. A voz da personagem só será definida após escuta das [três candidatas](demonstracao/vozes/LEIA-ME.md).
- O modelo acertou a mudança de Bruno para Breno. Ainda há perguntas automáticas, interpretações genéricas e suposições. A mudança de persona não resolve sozinha essas limitações.

## Ambiente e método

Ryzen 5 5500U, 6 núcleos e 12 processadores lógicos, Windows 11 x64, 15,35 GiB utilizáveis, CPython 3.13.17 e Ollama 0.40.21. O servidor reportou 0 bytes em VRAM para o Qwen de referência. A referência inicial foi de 16.384 tokens. A instalação final usa 8.192 tokens e seis threads após o teste prolongado. A série inicial de conversa de cada versão ocorreu na bateria. A matriz começou na tomada. Outros processos continuaram abertos. Temperatura do processador indisponível. O relatório não mede pico de memória total nem a interferência de cada aplicativo.

P90 pelo posto superior, teto de 0,90 × n. Tempos em segundos, salvo indicação. O teste frio parte do serviço Ollama ativo sem o modelo na RAM. O cache de arquivos do Windows não foi limpo. O teste quente verifica reutilização do motor. A troca de contexto ou threads pode recarregar o processo. As estatísticas abaixo distinguem inferência, comandos locais e tempo percebido na janela.

## 0.4.4 e 0.4.5

O relatório de auditoria original está na pasta de projetos, em `Meddie_0.4.5_Auditoria_e_Plano_2026-12-14_v1.md`. A versão de origem tinha 138 testes, 134 aprovados, três falhas de caminhos Windows e um teste opcional. A auditoria reproduziu também a paralisação da fila de eventos por argumento inesperado em `_note`, o aceite indevido de streaming incompleto e uma leitura imprecisa do cache.

Os mesmos dez pedidos, na mesma ordem, foram usados nas duas versões. Saudação, piada do café, nome, correção, recuperação do nome, hora, 18 × 7, impaciência, definição de concreto e resumo. A 0.4.5 resolveu dois por regra. As linhas de Qwen na 0.4.5 incluem oito pedidos. A série A usa a primeira revisão da persona no núcleo independente. A série B usa a persona instalada, na configuração de referência de 16.384 tokens com Tk e persistência em pasta temporária. Não houve controle de semente nessas séries. A comparação é descritiva.

| Medida | n | Mín. | Mediana | P90 | Máx. |
|---|---:|---:|---:|---:|---:|
| 0.4.4 · primeiro token Qwen | 10 | 1,009 | 1,370 | 1,575 | 1,890 |
| 0.4.5 A · primeiro token Qwen | 8 | 0,872 | 1,644 | 2,536 | 2,536 |
| 0.4.5 B · primeiro token Qwen | 8 | 1,810 | 2,648 | 3,633 | 3,633 |
| 0.4.4 · resposta Qwen | 10 | 2,555 | 4,545 | 10,233 | 10,535 |
| 0.4.5 A · resposta Qwen | 8 | 2,311 | 7,737 | 15,121 | 15,121 |
| 0.4.5 B · resposta Qwen | 8 | 4,816 | 5,874 | 11,202 | 11,202 |
| 0.4.5 B · envio até janela liberada, todas as rotas | 10 | 0,045 | 5,479 | 9,693 | 11,238 |
| 0.4.4 · tokens/s | 10 | 4,315 | 4,789 | 5,251 | 5,380 |
| 0.4.5 A · tokens/s | 8 | 3,239 | 3,966 | 6,062 | 6,062 |
| 0.4.5 B · tokens/s | 8 | 4,801 | 5,266 | 5,675 | 5,675 |

O preparo isolado da 0.4.4 levou 26,327 s. Na série A da 0.4.5 foram 24,568 s, dos quais 13,963 s de carga e 9,849 s de processamento do prompt. O prompt inicial passou de 574 para 372 tokens nessa revisão intermediária. Na série B a janela transparente já estava mapeada aos 1,027 s desde o início do script e o motor ficou pronto aos 27,217 s. O tempo do lançador .bat e a percepção do usuário não entram nessa amostra. Os dez pares de pergunta e resposta chegaram ao arquivo temporário, com zero erros de callback.

Em cinco intervalos de aproximadamente um segundo após a conversa, o processo Python da janela consumiu em média 0,13% da capacidade total de 12 processadores lógicos. O teste exclui o servidor Ollama, outros processos e a escuta passiva. Nos olhos, uma amostra isolada com 226 itens de Canvas, janela 1120 × 740 e perfil normal registrou 21,4 FPS em fala simulada, 6,4 em repouso e zero com a janela oculta.

## Matriz de inferência

Resultados brutos e estatísticas dos 28 cenários. Semente 45, duas perguntas por cenário após preparo, uma de apresentação e uma com nome e cálculo. Variações unitárias de orçamento, lote, temperatura, top-p, top-k, penalidade de repetição, permanência e raciocínio completaram a grade de contextos e threads. O teste ajusta o histórico ao espaço disponível. Os valores de RAM são os reportados pelo Ollama para o modelo. A tabela usa medianas e cada linha tem apenas duas respostas.

| Contexto | Threads | Modelo MiB | 1º token | Tokens/s | Resposta |
|---|---|---:|---:|---:|---:|
| 4.096 | auto | 2.778 | 1,72 | 6,87 | 3,71 |
| 4.096 | 4 | 2.778 | 1,70 | 6,84 | 3,77 |
| 4.096 | 6 | 2.778 | 1,54 | 6,42 | 3,62 |
| 8.192 | auto | 2.997 | 1,49 | 7,12 | 3,48 |
| 8.192 | 4 | 2.997 | 1,54 | 7,06 | 3,41 |
| 8.192 | 6 | 2.997 | 1,28 | 7,67 | 3,05 |
| 12.288 | auto | 3.133 | 1,52 | 7,49 | 3,34 |
| 12.288 | 4 | 3.133 | 1,68 | 6,45 | 3,59 |
| 12.288 | 6 | 3.133 | 1,69 | 6,72 | 3,63 |
| 16.384 | auto | 3.269 | 12,02 | 6,47 | 14,08 |
| 16.384 | 4 | 3.269 | 1,72 | 6,08 | 4,13 |
| 16.384 | 6 | 3.269 | 1,65 | 6,66 | 3,83 |

**Na primeira comparação de velocidade, 8.192 e seis threads se destacaram.** Esse par teve o melhor tempo inicial da amostra e economizou 272 MiB em relação à referência. Reduzir a janela também reduz o histórico direto e pode antecipar resumos. A decisão final também levou em conta a série longa descrita abaixo. A mediana 12,02 s da referência inclui uma recarga em que o primeiro token levou 22,34 s. Em outra ocasião, com 1.024 tokens de saída, houve recarga e o primeiro token levou 24,88 s. As duas observações foram mantidas. Não se pode atribuir esses atrasos somente à janela ou ao limite de saída.

**Intercorrências.** Das 82 etapas, 79 foram concluídas, duas ficaram sem texto e uma falhou. Com `think=true`, as duas respostas consumiram 192 tokens cada, sem conteúdo visível, em aproximadamente 34 s por tentativa. O perfil de produção mantém `think=false`. O avaliador usou a string inválida `-1` para permanência. Corrigi o ensaio para `-1m`, o valor da interface, e retestei a solicitação isoladamente. O servidor confirmou vencimento distante e o modelo de teste foi liberado. Não foi testada a expiração física ao fim dos três perfis. O menor valor de RAM disponível observado nas amostras após cada etapa foi de 1.639 MiB. A presença de uma palavra ou número na resposta não certifica correção semântica.

## Partidas e estabilidade prolongada

A suíte final da instalação executou 189 testes em 8,155 s com o perfil final de 8.192, com 188 aprovações e um caso opcional ignorado. O teste ignorado foi executado separadamente contra o Qwen real da máquina e passou, recuperando o código 4729. A prova do Qwen usou o código da cópia de desenvolvimento na configuração de referência. Também confirmei o início e o encerramento dos servidores stdio de Codex e Claude com o Python da instalação, banco temporário e duas tarefas fictícias. Houve recusa cruzada e bloqueio da leitura após revogação. Os testes de áudio não abrem o microfone físico.

Partidas e interrupção do primeiro avaliador. O alvo das medições foi o preparo do motor em cada sessão, fora da inicialização gráfica.

| Preparo do motor | n | Mín. | Mediana | P90 | Máx. |
|---|---:|---:|---:|---:|---:|
| Modelo descarregado | 3 | 20,135 | 20,290 | 20,850 | 20,850 |
| Tentativa de reutilização | 10 | 0,731 | 0,779 | 16,079 | 20,275 |

As oito retomadas abaixo de 1 s reutilizaram 398 tokens. Nas duas lentas o Ollama reportou zero tokens de cache e gastou 15,545 e 15,584 s reprocessando o prompt. Uma delas também teve 4,17 s de carga. A presença na RAM, por si só, não garante que o contexto esteja pronto. A causa de descarte do cache ficou indeterminada. As três partidas frias consumiram de 13,73 a 16,16 s só no processamento do prompt. Reduzir o prefixo fixo é uma hipótese útil para a próxima rodada, condicionada a repetir os testes de personalidade e memória.

O primeiro avaliador da sessão contínua não informou o nome da série ao coletor. A Meddie produziu a resposta e o coletor falhou em seguida com `AttributeError`. Corrigi o argumento, conferi as 70 entradas simuladas e separei a repetição. Não somei o turno do ensaio interrompido às amostras válidas.

### Resultados de conversa contínua

Conservei os dois ensaios separados. O ensaio de 16.384 tokens parou aos 755,22 s por pressão de memória durante uma pausa após 29 mensagens, todas concluídas. Os primeiros 29 turnos tiveram mediana de 2,718 s até o primeiro token, 9,702 s até o fim, 41 tokens de saída e 6,32 tokens/s. Os mesmos pedidos com 8.192 tokens, seis threads e histórico de 5.900 apresentaram 1,774 s, 4,536 s, 16 tokens e 6,026 tokens/s. Parte da redução de tempo vem do texto mais curto. A amostra não permite atribuir o ganho só ao contexto, às threads ou à versão.

No ensaio de 8.192 tokens, o Qwen respondeu aos 70 pedidos em uma sessão do núcleo de 1.804,63 s com pausas entre envios. O histórico terminou com 70 trocas e ocupação estimada de 4.842 tokens. O mínimo de RAM disponível medido ao fim de etapas foi de 1.645 MiB. Nenhuma resposta chegou vazia, interrompida ou marcada como cortada. O preparativo inicial durou 21,26 s e foi medido fora da sessão. Este teste não incluiu a interface, o microfone nem a síntese. Não salva a conversa sintética em disco.

| Indicador na sessão de 8.192 | n | Mín. | Mediana | P90 | Máx. |
|---|---:|---:|---:|---:|---:|
| Primeiro token · todas | 70 | 0,968 | 2,017 | 2,623 | 3,157 |
| Primeira frase | 70 | 2,840 | 4,785 | 6,908 | 8,594 |
| Tokens/s | 70 | 4,758 | 5,799 | 6,348 | 6,637 |
| Resposta completa · todas | 70 | 2,840 | 4,785 | 15,215 | 18,282 |
| Primeiro token · curtas | 30 | 0,968 | 1,814 | 2,356 | 2,683 |
| Primeiro token · médias | 30 | 1,230 | 1,931 | 2,192 | 2,292 |
| Primeiro token · longas | 10 | 2,520 | 2,704 | 2,970 | 3,157 |
| Resposta completa · curtas | 30 | 2,840 | 4,444 | 5,238 | 5,454 |
| Resposta completa · médias | 30 | 4,127 | 4,844 | 5,840 | 6,204 |
| Resposta completa · longas | 10 | 14,830 | 16,392 | 18,139 | 18,282 |

As perguntas de memória incluíram dez mudanças de nome. O nome esperado apareceu nas dez consultas posteriores e nos dez pedidos de planejamento que exigiam o nome. Nas dez contas com livros, o resultado esperado apareceu por extenso nas dez respostas, sem algarismos. O verificador original buscava somente a sequência numérica. No ensaio maior de contexto isso deixou quatro casos inconclusivos, pois o texto não foi guardado. A conferência de expressão ou nome não avalia a naturalidade, a ausência de contradições ou toda a lógica de uma resposta.

**Decisão para o Acer.** Adotei 8.192 tokens e seis threads como ponto de partida por consumo de memória e estabilidade observada. O histórico direto passou de 12.100 para 5.900 tokens estimados. Trechos antigos podem entrar mais cedo em resumo. A referência original da 0.4.5 está em `config.referencia-16k.json`. O servidor, a versão anterior e as credenciais foram preservados. Confiança moderada para conversas curtas e baixa para uso simultâneo com planilhas grandes, áudio e navegador, ainda sem ensaio controlado conjunto.

## Conversa por voz

[Falas, versões e ensaios de transcrição](demonstracao/vozes/LEIA-ME.md) · Primeira série · Complemento

A primeira série terminou com doze interações concluídas e foi interrompida pela proteção de energia ou memória. A leitura seguinte mostrou o notebook na bateria. A primeira tentativa de complementar a série falhou antes de transcrever porque o simulador apontava para uma pasta sem modelos. Após corrigir o caminho, os oito turnos restantes foram executados na instalação definitiva. Os registros desses oito confirmam tomada conectada. A bateria de testes teve dez pares com modos alternados, incluindo repetições. Cada turno usou uma sessão nova e uma fala sintética em português gerada localmente.

O ensaio passou pelo detector Silero, Whisper Base INT8, roteador, Qwen quando necessário, segmentador, Maria e fila de saída. A entrada substituiu o microfone por blocos em memória e a saída aceitou PCM sem o atraso de um dispositivo. O cronômetro parte da última janela considerada fala pelo detector. A pausa final usou o relógio do teste e os blocos de fala foram entregues de forma acelerada. Os números não medem o som ouvido pela pessoa. A geração só entra após o reconhecimento de uma mensagem.

| Última atividade detectada até primeiro bloco de áudio | n | Mín. | Mediana | P90 | Máx. |
|---|---:|---:|---:|---:|---:|
| Progressivo · todas as rotas | 10 | 1,206 | 5,251 | 6,999 | 8,386 |
| Completo · todas as rotas | 10 | 1,222 | 7,776 | 8,686 | 8,998 |
| Progressivo · Qwen | 8 | 3,760 | 5,777 | 8,386 | 8,386 |
| Completo · Qwen | 8 | 3,442 | 8,110 | 8,998 | 8,998 |
| Progressivo · comando local | 2 | 1,206 | 1,226 | 1,247 | 1,247 |
| Completo · comando local | 2 | 1,222 | 1,223 | 1,224 | 1,224 |
| Só transcrição após fechar a captura, durações variadas | 20 | 0,763 | 0,874 | 1,089 | 1,494 |

O modo progressivo entregou áudio antes do final da geração em seis das oito respostas do Qwen. A meta de primeiro áudio em até 5 s de mediana continua aberta. Respostas em uma frase oferecem pouca oportunidade de sobreposição. O teste específico de transcrição de 5 s com dica de nomes no Whisper Base teve mediana de 2,020 s em três amostras. Não se deve substituir esse número pela mediana dos 20 trechos de duração variada.

**Falha de entendimento identificada.** Na rodada curta, o Whisper transcreveu “Que horas são?” como “Que oração”. Isso desviou dois pedidos de hora para o Qwen. Testei três listas de vocabulário com seis frases sintéticas. A dica “Lenik, Meddie, que horas são?” recuperou a pergunta certa, preservou “Que oração bonita!”, o nome Lenik, a data e duas perguntas de controle. A dica foi incorporada após as medições. Também ampliei a calculadora para “diga só o resultado de 3 mais 5”. O roteador não transforma “oração” em horário. As vinte medições anteriores foram preservadas sem ajustes retroativos.

**Teste integrado final.** Com o perfil de 8.192 e seis threads, janela Tk transparente, Silero, Whisper Base e Maria reais, o motor indicou pronto aos 13,32 s em uma única amostra. A entrada digital sintética foi reconhecida como “Que horas são?” e “Diga só o resultado de 3 mais 5.”. As respostas foram “17:50” e “8”. A saída recebeu 85.287 e 33.260 amostras de áudio respectivamente e a escuta simulada reabriu após cada uma. Digitando em seguida uma pergunta sobre o resultado, o Qwen retomou o 8. Três respostas salvas em pasta temporária, sem erro de callback. Esse teste complementa as vinte medições anteriores.

## Cobertura por recurso

Cada linha indica o melhor nível sustentado pela evidência disponível. A validação com Lenik é separada da validação técnica com dados fictícios. A versão não foi promovida à instalação principal.

| Recurso | Estado | Evidência ou limite |
|---|---|---|
| Pasta independente, ambiente e arquivos de modelos | TESTADO AUTOMATICAMENTE | Conferência por SHA-256 de 16 arquivos de modelos e `pip check` no ambiente da 0.4.5 |
| Chat, alterações de nome, cálculo e hora | TESTADO AUTOMATICAMENTE | Sessão com Tk, Ollama e dez mensagens fictícias. Memória real com código 4729 |
| Fila editável e cancelável, inatividade e histórico | TESTADO AUTOMATICAMENTE | Testes de encerramento, gravação, troca de configurações no preparo, falha e evento atrasado |
| Perfis e recuperação do contexto | TESTADO AUTOMATICAMENTE | Corte sinalizado por `length`, continuação, rejeição de resumo malformado, prioridade de fato manual |
| Conversação natural, humor, correções e incerteza | PARCIALMENTE IMPLEMENTADO | Correção de nome funcionou. Ainda surgiram ofertas genéricas, pergunta desnecessária e suposição sobre cansaço. A definição de concreto foi ambígua |
| Roteador de data, hora, conversões, contas e controles | TESTADO AUTOMATICAMENTE | Casos determinísticos e ambíguos, sem inferência para comandos reconhecidos |
| Microfone, VAD e turnos de até 180 s | PARCIALMENTE IMPLEMENTADO | Silero real com PCM sintético, dispositivos simulados, 30 e 120 s em memória, controle de limite. Sem ensaio acústico |
| Transcrição local Tiny, Base, Small | TESTADO AUTOMATICAMENTE | Três vozes sintéticas. Base provisória. Vocabulário técnico, fiscal e nomes variados ainda precisam de amostras humanas |
| Síntese, normalização, fila por frase e interrupção | TESTADO AUTOMATICAMENTE | Três WAV reais, 20 turnos sintéticos, ordem da saída, erro simulado, cancelamento, espera de 250 e 45 ms com driver falso |
| Identidade vocal definitiva | PENDENTE | Lenik escolhe após ouvir as candidatas |
| Modo visual, rastreamento do cursor e olhos | TESTADO AUTOMATICAMENTE | Janela real com áudio simulado, ocultação, mudança de estado e fechamento animado |
| Painel de diagnóstico e configurações | TESTADO AUTOMATICAMENTE | Janelas Tk e perfis. RAM e CPU dependem de psutil. A residência é a última amostra |
| Central MCP, SQLite e Obsidian | TESTADO AUTOMATICAMENTE | Dois clientes stdio em processos locais e base fictícia, recusa cruzada, revogação, registro de parecer, leitura local |
| Execução autenticada do Codex | IMPLEMENTADO | Reserva e cancelamento testados com substitutos. Nenhuma tarefa foi enviada a serviço externo nesta validação |
| Monitor de documentos e bandeja | PARCIALMENTE IMPLEMENTADO | Regressões e abertura no Windows. Fluxo de trabalho do usuário, notificações reais e suspensão prolongada ainda pendentes |
| Coordenação de recursos e retomada | PARCIALMENTE IMPLEMENTADO | Uma geração principal, cancelamento, política de RAM e energia. Disputa com serviços externos não é controlada. Retomada após suspensão física pendente |
| Núcleo para a Casa da Meddie | TESTADO AUTOMATICAMENTE | Eventos consumidos sem Tk, identificadores de sessão, conversa, mensagem e geração |
| Linux nativo | BLOQUEADO | Sessão atual em Windows. Sintaxe de scripts e testes portáveis verificados. Instalação nativa e áudio Linux não ensaiados |
| Instalação limpa em outro computador | PENDENTE | Ambiente de desenvolvimento instalado e conferido. Instaladores completos em máquina limpa ainda precisam de prova |
| Uso real com fala longa, ruído, eco e fones | PENDENTE | Exige uma pessoa falando no ambiente e avaliando som e naturalidade |

Nenhuma linha recebeu **VALIDADO EM USO REAL** para a experiência pessoal completa. WhatsApp, controle financeiro, controle irrestrito do PC, aplicativo móvel e servidor remoto ficaram fora desta versão.

## Como reproduzir

No Windows, abra PowerShell na pasta da versão. Execute um ensaio por vez e feche outros clientes do Ollama. Os casos com `--real` consomem CPU, podem recarregar o motor e não devem ser iniciados em paralelo com uma conversa. Os nomes de saída abaixo são novos. Para repetir, escolha outro nome.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -t . -q
.\.venv\Scripts\python.exe -B avaliacao\validar_045.py --comparar "..\Meddie 0.4.4" --matriz completa --serie sonda
.\.venv\Scripts\python.exe -B avaliacao\validar_045.py --real --matriz completa --serie sonda --saida nova_sonda.json
.\.venv\Scripts\python.exe -B avaliacao\ensaio_voz.py --real --pares 10 --saida nova_voz.json
.\.venv\Scripts\python.exe -B avaliacao\aceitacao.py --real --saida nova_aceitacao.json
```

O segundo comando roda em simulação. Seu tempo não tem valor de desempenho. O terceiro varia parâmetros com perguntas curtas. O quarto usa Maria em memória no Windows. Para reproduzir a referência inicial da matriz, rode em uma cópia separada com `config.referencia-16k.json` como `config.json`. O quinto reserva tempo para três preparos frios, dez quentes e 70 mensagens em uma sessão de pelo menos meia hora. A proteção deste último ensaio encerra a execução se o notebook for para a bateria, outro modelo aparecer ou a RAM disponível permanecer abaixo de 1,25 GiB por um minuto. Abaixo de 0,85 GiB o ensaio para de imediato. Para medir apenas a sessão compacta, acrescente `--somente-sessao --compacta`. Na primeira execução em 16.384 a proteção agia assim que a leitura ficava abaixo de 1,25 GiB.

## Aceitação com Lenik

1. Em ambiente silencioso, teste a hora e o próprio nome. Confira a transcrição se a resposta parecer fora de contexto.
2. Ative **fala longa**. Dite uma ideia de obra com uma pausa de alguns segundos, corrija um valor no meio e conclua. Deve entrar uma única mensagem. Confirme o valor corrigido e continue por texto.
3. Com alto-falantes, observe se a escuta só reabre depois da resposta e se nenhuma fala da Meddie retorna como pedido. Repita com fones, ventilador e digitação. Teste **Interromper**, **Silenciar** e **Voltar ao chat**.
4. Escolha a voz pelo timbre, clareza dos números, ritmo e naturalidade das cinco falas. Maria começa como padrão de teste. Helena é a próxima candidata para comparar pelo tempo de síntese. Dora foi a mais lenta no equipamento.
5. Abra **Estilo → Diagnóstico**. Confirme o comportamento com as ferramentas habituais abertas. Se a memória cair, teste o modo de permanência Econômico e, em seguida, o reconhecimento Tiny. Verifique especialmente nomes, datas e valores monetários.
