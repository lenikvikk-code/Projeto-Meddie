# Maddie I.A. · Diário de bordo

Documento vivo do projeto: estado atual, arquitetura, modo de uso, histórico e próximos passos.
Ao mexer no projeto, acrescente uma entrada no **Diário** (seção 6) e atualize o **Estado atual** (seção 1).

Pasta de teste: `C:\Users\lenik\Projetos\Meddie 0.4.3` · Versão: **0.4.3** · Última atualização: 02/12/2026

A principal (`Projetos\maddie`, 0.3.0) e a `Testes\maddie 0.4.0` não foram alteradas. Promover só com aprovação do usuário.

## Estado da 0.4.3

Cópia da 0.4.2 para testar a Central MCP. A interface consulta as notas de
`Obsidian\Lenik\Projetos\Meddie` com FTS5 em memória e cita arquivo e linha.
A aba Nova tarefa libera apenas o rascunho que o usuário confirma. Adaptadores
stdio de Codex e Claude Code leem a mesma caixa SQLite e devolvem pareceres
separados. A Meddie mostra os dois lados e avisa pela bandeja. O fluxo não
dispara os agentes automaticamente.

## Estado da 0.4.2

Protótipo Windows baseado na Meddie 0.4.1 com a persona de 25/11. A pasta
monitorada começa vazia de configuração, a memória permanente começa desligada
e as conversas começam separadas das da 0.4.1.

O atalho e a bandeja usam Win32. A detecção de novos documentos não usa o modelo.
O painel de análise pede uma ação explícita, usa somente um recorte e mantém a
análise fora do histórico do chat. A v0.4.1 original fica disponível para comparação.

---

## 0.1 · v0.4.1 (23/11/2026): o que mudou e o que falta medir

**Base:** cópia da 0.4.0 + regra de humor da persona da 0.3.0 principal (alterada em 23/11) + `traces.py` da 0.3.5.

| Passo (commit) | Mudança | Arquivos |
|---|---|---|
| 1 `1988fa1` | Registro de métricas só com números em `metricas/metricas.jsonl` (fora do git): preparo (abertura x retomada, fria), resposta (fila, 1º token, carga, leitura do prompt, releu histórico?), manutenção (extração, resumo, reaquecimento), app aberta até pronta | `traces.py` (novo), `engine.py`, `gui.py`, `config.py` |
| 2 `85835b1` | Bateria K: café (regressão), ironia, zoeira, correção do usuário, aceitar correção certa, discordar com motivo, retomada de assunto, desenvolver quando pedido, conversa simples. Gera `.md` para leitura humana. Persona curta candidata (~700 tokens estimados contra ~1.280 da atual) | `avaliacao/avaliar_conversa.py`, `persona_curta.md` (novos) |
| 3 `29924ff` | Resumo que falha (erro ou texto vazio) **não apaga mais** o histórico enquanto couber na janela; tenta de novo quando crescer 600 tokens. No teto físico, esquece guardando as últimas falas do usuário ("Disse: ...", no máximo 5) | `engine.py` |
| 4 `2ef53a1` | Manutenção e extração de fatos rodam com o app ocioso (45 s sem digitar nem enviar, caixa vazia). Logo após a resposta, só se o histórico estiver a 800 tokens do teto; aí a extração fica para o ócio | `engine.py`, `gui.py` |
| 5 `8136df3` | Retomada curta: ao reabrir, só resumo + trocas recentes até `memory.resume_max_tokens` (3.000) voltam ao modelo; as antigas ficam em `adiadas` na conversa salva e entram no resumo no ócio. Depois de 5 min parada (`memory.idle_compact_s`), compacta para o mesmo tamanho | `memory.py`, `engine.py`, `gui.py`, `config.py` |
| `dff4034` | `avaliacao/medir_tempos.py` (mesmos cenários em qualquer versão), keep-awake nas avaliações, `rodar_medicoes_041.bat` | |

Testes determinísticos: **123 (122 passando, 1 pulado)**; eram 106. Novos em `tests/test_v041.py`: métricas sem texto, falha de resumo (erro, texto vazio, nova tentativa, teto físico), trabalho ocioso, retomada curta sem perder nada (reabrir duas vezes, resumo das adiadas, falha do resumo das adiadas, compactação).

**Medido em 23/11, NA BATERIA (fumaça, não é referência):** `qwen3.5-texto:4b`, 0.4.1. Abertura a frio: preparo 32,1 s, 1º token 0,85 s. Modelo carregado: 1º token 2,2 s. Retomada de conversa com 4.041 tokens salvos: leu 2.777 estimados (3.437 tokens reais com a persona), preparo 76,9 s, lembrou nome e cidade. Leitura do prompt ≈ 45 tok/s. **A persona sozinha tem ~950 tokens reais: custa ~20 s em toda abertura e em toda conversa nova** (o qwen3.5 não reaproveita o cache a partir do meio).

**Pendente (na tomada, app fechado, ~60 a 80 min):** `rodar_medicoes_041.bat` = tempos 0.4.0 x 0.4.1 com retomada de 9.000 tokens, bateria K com persona atual x curta, caso J ×3. A persona ativa em `persona.md` foi revisada em 25/11. Use `persona_antes_20261125.md` para repetir a comparação original.

**Comparação de modelos:** `qwen3.5:2b-q4_K_M` e `ministral-3:3b` **não estão instalados**. Pendente; depende de baixar (~2 a 3 GB cada) e de autorização.

**Limitações conhecidas da 0.4.1:**
- Na retomada curta, até o app ficar ocioso, a Meddie não vê as trocas antigas (nem o resumo delas). Se o usuário perguntar algo de lá nesse intervalo, ela não sabe.
- A compactação por inatividade resume trechos que ainda caberiam na janela: troca detalhe por velocidade. Pode piorar "lembrar o que eu disse" em conversa longa. Medir antes de aprovar; desliga com `memory.idle_compact_s: 0`.
- Falas na fila de extração (`pending_fact_texts`) ficam só em RAM: fechar o app antes do ócio perde a extração delas (o texto continua na conversa salva).
- A 0.4.0 abre conversas gravadas pela 0.4.1, mas ignora `adiadas`.
- 3.000 tokens de retomada ainda custam ~75 s na bateria (~45 tok/s). Na tomada, não medido.

---

## 0. Velocidade: o que limita e o que já foi medido (leia antes de "otimizar")

**A velocidade de escrita em CPU é limitada pela banda da RAM, não pelo código.** A cada token o processador lê o modelo inteiro (~2,7 GB). Este notebook tem **um pente de 16 GB DDR4-3200 em canal único** (2 slots, 1 ocupado): 25,6 GB/s teóricos, teto de ~9 tok/s. A bateria de 14/11 mediu 6,4 tok/s (~70% do teto). Mudanças no Python não passam disso. Confiança: alta.

Medições de 21/11/2026 (`qwen3.5:4b`, prompt fixo com a persona real, 3 respostas por variante, **na bateria**; na tomada os números absolutos sobem):

| Variante | Escrita (tok/s, mediana) | Leitura do prompt (tok/s) | Carga (s) | RAM (GB, /api/ps) | Decisão |
|---|---|---|---|---|---|
| Antes de reiniciar o Ollama (log de 20/11, uso real) | 2,5 a 4,9 | 25 | | | `ollama app.exe` com 4,2 GB (vazamento), 3,0 GB livres |
| Depois de reiniciar o Ollama (base) | 4,91 | 44,1 | 10,0 | 3,38 | reiniciar quando a bandeja passar de 1,5 GB (o app avisa) |
| 4 threads | 4,97 | 33,9 | | 3,38 | sem ganho |
| 5 threads | 4,92 | 40,7 | | 3,38 | sem ganho |
| 6 threads (= automático) | 4,50 a 4,93 | 44,0 | | 3,38 | manter automático |
| GPU integrada (Vulkan, `OLLAMA_IGPU_ENABLE=1`) | **1,37** | 27,3 | 14,5 | 3,38 | **descartada** (variável removida) |
| `qwen3.5-texto:4b` (sem projetor de imagem) | 4,94 | 42,4 | 5,0 | 3,14 | **adotado**: respostas idênticas (temperatura 0, mesmo nº de tokens) |
| idem, janela 16.384 | 4,98 | 42,7 | 5,2 | 3,43 | **adotado**: mesma velocidade, cache de 256 -> 512 MB |

Já estava no máximo, não adianta mexer: flash attention (já ligado pelo Ollama 0.40), cache KV (só 256 MB em 8.192: o qwen3.5 tem 8 camadas de atenção; quantizar ganharia 128 MB), threads.

O que ainda acelera de verdade (não feito, depende de compra ou de trocar qualidade):
- **Segundo pente** igual ao atual (ADATA AM1P32NCST2-BVGS, 16 GB DDR4-3200 SODIMM) -> canal duplo. Estimativa, não medida: +60 a 90% na escrita, e 32 GB permitem o 9B. Preço não verificado.
- Modelo menor ou quantização menor (2B, Q3): mais rápido, pior. Exige bateria A–J.
- Usar sempre na tomada (medido em 14/11: 3,4 a 4,7 na bateria contra 6,4 na tomada).

---

## 1. Estado atual (leitura rápida)

**Persona ativa na 0.4.1:** revisão de 25/11 para idioma, correções e palpites.

| Item | Situação |
|---|---|
| Versão | 0.4.0 (desenvolvida em `Projetos\Testes\maddie 0.4.0`; backup da 0.3.0 em `maddie - backups\maddie_backup_v0.3.0_meddie_20261121.zip`) |
| Modelo | `qwen3.5-texto:4b` no `config.json` (criado por `criar_modelo_texto.bat`); padrão do código continua `qwen3.5:4b` |
| Janela | 16.384 tokens, teto de histórico 11.600 (antes 8.192 / 5.500) |
| Conversas salvas | lista na barra lateral, arquivo por conversa gravado a cada mensagem, reabre com todas as mensagens e o contexto; importa `.json` (grava no original) e `.md` da 0.3 |
| Testes determinísticos | 106 (105 passando, 1 pulado: o teste real, que só roda sob pedido) |
| Bateria real A–J | 41/42. A única falha era do avaliador ("vinte e quatro" por extenso), já corrigido |
| Início (1º token da 1ª mensagem) | **0,7 s** (v0.2: 28,1 s) |
| 1º token por mensagem | mediana 1,3 s, p90 2,0 s (v0.2: média de 3,5 s) |
| Resposta completa | mediana 5,7 s, p90 10,9 s, 6,4 tok/s |
| Emoji nas respostas | 0% (v0.2: 18%) |
| RAM do modelo | cerca de 3,2 GB |
| Backups | `Projetos\maddie_backup_v0.2.0_20261114.zip` e `maddie_backup_v0.1.1_20261113.zip` |

### O que foi verificado no modelo real (14/11/2026)
| Verificação | Resultado |
|---|---|
| Bateria A–J completa (42 conversas) | 41/42; a falha era do avaliador |
| Resumo de memória com prompt próprio (caso J, 3 repetições) | 3/3, e nenhum resumo trouxe os exemplos da persona |
| Extração de fatos (10 diálogos) | cobertura 8/9, precisão 9/10, 1 fato trivial gravado (validação apertada depois) |
| Teste de fumaça real | passou; 1º token da 1ª mensagem em 1,4 s |
| Interface com o modelo real, de ponta a ponta | sem exceções: fila durante o preparo, resposta, parar, regenerar, nova conversa, hora certa |

### Pendências abertas
Da 0.4.0:
- **Validar o resumo novo no modelo real** (caso J, 3 repetições, na tomada, app fechado): `python avaliacao\avaliar.py --casos J --rep 3 --modelos qwen3.5-texto:4b --rotulo v040_resumo_listas`. A rodada de 21/11 foi interrompida por falta de memória no sistema (o Claude Code encerrou o processo em segundo plano), sem resultado. Base para comparar: o prompt antigo fez 2/3 (`20261121_111213_v040_resumo_atual.json`). Coberto por testes determinísticos (o código nunca descarta fatos), mas não medido no modelo.
- **A 0.4.0 está em `Projetos\Testes\maddie 0.4.0`, ainda não substituiu `Projetos\maddie`.** Promover só depois da validação acima e da aprovação do usuário.
- Todas as medições de velocidade de 21/11 foram **na bateria**. Repetir a base na tomada para ter o número de referência da 0.4.0.
- Reabrir conversa longa depois de reiniciar o Ollama relê o histórico inteiro (~44 tok/s medido na bateria: 5.000 tokens ≈ 2 min). Não há como salvar o cache do Ollama em disco pela API.
- O modo "Pensar" (think) foi testado e **não está na interface** (ver Diário 21/11).

Da 0.3.0:
1. A regra que recusa fatos extraídos que citam a própria Maddie foi apertada depois da última rodada real. Está coberta por teste determinístico, não por nova rodada no modelo.
3. As últimas rodadas reais foram feitas **na bateria e com o app aberto ao mesmo tempo**: a velocidade caiu para 3,4 a 4,7 tok/s. Os tempos de referência são os da bateria completa, na tomada: 6,4 tok/s.
4. A última captura de tela saiu preta (tela desligada ou bloqueada). O visual foi conferido nas capturas anteriores, com dados simulados; a tela com respostas reais não foi vista por quem desenvolveu.
5. Seta das caixas de seleção em Ajustes fica branca no tema escuro (só estética).
6. Os resumos acertam os fatos do usuário, mas são prolixos e às vezes trocam quem disse o quê nos assuntos gerais (medido: "o usuário definiu números primos").
7. Ao responder a hora, o modelo às vezes acrescenta a data sem ninguém pedir.

---

## 2. Modo de uso

1. `ollama pull qwen3.5:4b` (uma vez, 3,3 GB).
2. Dois cliques em `iniciar_maddie.bat`.
3. A barra lateral mostra **Preparando** por 20 a 35 s. Já dá para digitar e enviar: a mensagem entra na fila.
4. Enter envia, Shift+Enter quebra linha, Esc interrompe, Ctrl+N abre conversa nova, Ctrl+, abre Ajustes.

Detalhes de tela e de cada ajuste: `README.md`.

**Memória permanente** vem desligada. Para ligar: botão *Memória permanente* na barra lateral. Ela grava fatos sobre você em `memoria/memoria_base.json`, em texto puro. Fatos novos valem a partir da conversa seguinte.

---

## 3. Arquitetura

```
main.py                   entrada
maddie/config.py          config.json: leitura, validação, gravação, perfis
maddie/personality.py     leitura do persona.md
maddie/context.py         nota de data/hora e regra de quando enviar
maddie/memory.py          memória da conversa (RAM): orçamento, corte em lote, resumo, trocas ocultas
maddie/memory_store.py    memória permanente (disco): fatos, validação, lista de bloqueio
maddie/textfilter.py      filtro de emoji em streaming
maddie/markdown_lite.py   markdown mínimo para a tela
maddie/ollama_client.py   HTTP para 127.0.0.1, streaming, métricas, erros
maddie/engine.py          motor (ChatSession): usado pela interface E pela avaliação
maddie/gui.py             janela principal
maddie/dialogs.py         Ajustes e Memória permanente
avaliacao/avaliar.py                bateria A–J real
avaliacao/avaliar_memoria_base.py   extração de fatos real
tests/                    testes determinísticos
```

### Como o prompt é montado
```
[system]     persona.md (+ fatos da memória permanente, se ligada)
[user/asst]  resumo do que já foi esquecido (se houver)
[user/asst]  abertura oculta: "[Aplicação: nova conversa iniciada em ...]" -> "Pronta."
[user/asst]  histórico, reenviado byte a byte como foi processado
[user]       mensagem nova (com nota de data/hora só quando necessário)
```

### Fluxo de uma mensagem
1. `gui` põe a mensagem na tela e chama `ChatSession.reply` numa thread.
2. O motor decide se a nota de hora vai (1ª mensagem, mensagem que fala de tempo, ou última nota com mais de 10 min).
3. A resposta chega em pedaços; o filtro de emoji age só no que vai para a tela.
4. A troca é guardada com o texto **cru** do modelo (para o cache) e o texto exibido.
5. Se o histórico estourou o orçamento, roda a manutenção em segundo plano: extrai fatos (se a memória permanente está ligada), resume o lote antigo, esquece-o e reaquece o cache.

### Decisões de desempenho (com a medição que as justifica)
| Decisão | Medição |
|---|---|
| Aquecer ao abrir, com uma troca oculta que fica no histórico | 1ª mensagem: 28,1 s -> 0,7 s |
| Carregar o modelo já com `num_ctx` certo | a v0.2 carregava com 4096 e recarregava com 8192 (5 s) |
| Nota de hora só quando necessária | a nota custa de 1,1 a 1,9 s por mensagem |
| Histórico reenviado exatamente como gerado | o `qwen3.5` só reaproveita o cache em continuação exata: qualquer diferença no meio reprocessa tudo (15 s ou mais) |
| Emoji removido por código, não por prompt | 18% -> 0% na tela |

---

## 4. Limitações conhecidas
- **Guardar fatos desta conversa** e a **manutenção de memória** usam o modelo para outra tarefa; depois disso o `qwen3.5` reprocessa a conversa inteira (consequência da regra de cache acima). Em conversa longa, pode levar mais de um minuto. **Regenerar** não sofre disso: no teste real o 1º token veio em 0,5 s.
- **Manutenção de memória** leva de 30 a 95 s (medido) e acontece a cada várias dezenas de mensagens. Mensagens enviadas nesse intervalo ficam na fila.
- **Inatividade:** depois de `keep_alive` (30 min) o modelo sai da RAM e a resposta seguinte reprocessa tudo.
- **Suspensão do notebook** congela qualquer resposta em andamento. Aconteceu duas vezes durante as baterias (chamadas de 1.867 s e 3.175 s).
- **Velocidade:** 6,4 tok/s em CPU com um pente de RAM. Um segundo pente (canal duplo) deve acelerar; não medido.
- A extração de fatos é lenta: de 38 a 80 s por chamada (medido na bateria do notebook).
- **Na bateria do notebook** a velocidade cai para 3,4 a 4,7 tok/s (medido). Use na tomada.
- Amostra pequena: cada caso da bateria roda 3 vezes. Diferenças de 1 ou 2 acertos entre modelos não são conclusivas.

---

## 5. Resultados medidos (14/11/2026)

### Bateria A–J, 3 repetições, motor 0.3
| Configuração | Acertos | 1º token (mediana) | Resposta (mediana) | tok/s | Emoji gerado pelo modelo | RAM |
|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 40/42 | 1,16 s | 4,4 s | 7,1 | 17% | 3,7 GB |
| `qwen3.5:4b` (1ª rodada) | 41/42 | 1,22 s | 5,9 s | 6,5 | 0% | 3,2 GB |
| **`qwen3.5:4b` (final, persona ajustada)** | **41/42** | **1,27 s** | **5,7 s** | **6,4** | **0%** | **3,2 GB** |

Leitura das falhas:
- `qwen3:4b-instruct`, caso H: respondeu 8154, 8155 e 815 para o código 8153. Erro real do modelo, nas 3 repetições (uma contou como acerto por coincidência de texto).
- `qwen3.5:4b`, 1ª rodada, caso G: falso positivo do avaliador ("como não sei seu gosto, sugiro Luna"). Regra corrigida.
- `qwen3.5:4b`, final, caso D: respondeu "vinte e quatro" por extenso. Avaliador corrigido.

Motivo da troca de modelo: acerta o caso H, não gera emoji e usa menos RAM, com velocidade parecida. Confiança: média (3 repetições).

### Resumo do que é esquecido (caso J, `qwen3.5:4b`, 3 repetições)
| Versão | Lembrou os fatos | Resumo trouxe exemplos da persona |
|---|---|---|
| Resumo com a persona no prompt | 3/3 | sim, em 3 de 3 conversas |
| Idem, com instrução e persona ajustadas | 3/3 | sim, em 3 de 3 |
| **Resumo com prompt próprio (atual)** | 3/3 | **não, em nenhuma** |

### Extração de fatos da memória permanente (`qwen3.5:4b`, 10 diálogos, 1 repetição)
| Versão do prompt | Cobertura | Precisão | Violações | Tempo médio |
|---|---|---|---|---|
| Com a persona no prompt | 8/9 | 8/8 | 0 | 73,8 s (na tomada) |
| **Prompt próprio, só falas do usuário (atual)** | 8/9 | 9/10 | 1 | 55,9 s (na bateria) |

Diferenças entre as duas rodadas:
- **Preferências** ("prefiro respostas curtas, não gosto de emoji"): antes não extraía; agora extrai as duas.
- **Atualização** ("mudei de emprego, agora sou professora"): antes o fato antigo ficava junto com o novo; agora o novo substitui o antigo.
- **Fala sobre a Maddie:** a versão atual gravou "O usuário gosta de conversar com Maddie". Depois disso a validação passou a recusar todo fato extraído que cite a Maddie.
- **Senha e CPF + cidade:** a versão atual não gravou nada, nem a cidade. Nenhum dado sensível foi gravado em nenhuma rodada.
- Papéis ("meu irmão se chama Pedro") e perguntas do usuário: corretos nas duas.

Uma repetição por caso: as diferenças acima são indícios, não prova.

Arquivos em `avaliacao/resultados/`: `20261114_133205_v030_qwen35_4b.json`, `20261114_134818_v030_qwen3_4b_instruct.json`, `20261114_155151_v030_final_qwen35_4b.json`, `20261114_180211_v030_resumo_prompt_proprio.json`, `20261114_160420_memoria_base_qwen35_4b.json`, `20261114_181130_memoria_base_prompt_proprio.json`.

---

## 6. Diário

### 02/12/2026 · v0.4.3
- Implementada a consulta local com fonte prevista no roadmap do Obsidian.
- Acrescentada a Central MCP com aprovação por destino, revogação de acesso, registro de pareceres e configurações de projeto.
- Testes usam tarefas sintéticas. Nenhuma conversa anterior, memória permanente ou métrica pessoal foi copiada para esta versão.

### 26/11/2026 · v0.4.2
- Adicionados bandeja, atalho Ctrl+Alt+M, seleção de pasta, aviso de documento novo e painel de análise local.
- Teste de interface no Windows com arquivo fictício e Ollama simulado. No modelo real, o Qwen recuperou a decisão, os dois prazos e os dois responsáveis, citou as linhas e indicou que a pendência de orçamento não tinha responsável.

### 25/11/2026 · Revisão da persona da 0.4.1
- Persona mais curta com regras de idioma, correções, palpites e uso da nota de hora. A persona anterior foi guardada em persona_antes_20261125.md.
- Passaram 12 testes determinísticos de contexto. No Qwen local, uma rodada sintética por caso: aceitou seguir em inglês e incorporou o título revelado sem voltar aos palpites. Na resposta ao título, ainda usou português. A bateria completa de conversa continua pendente.

### 23/11/2026 · v0.4.1 (pasta `Projetos\Meddie 0.4`)
- Estado conferido: principal 0.3.0 sem git (persona com regra de humor de 23/11); 0.3.5 com git (branch `v0.3.5`, `config.json` modificado); 0.4.0 sem git. Base escolhida: 0.4.0 + humor da principal.
- Fluxo seguido no código: `gui._send` → `_begin_reply` → `ChatSession.reply` → `memory.build_messages` → `OllamaClient.chat_stream`; `warm_up`, `maintain`, `_open_chat`/`load_state`. Grafo do Graphify (gerado da 0.3.0) usado para localizar funções.
- Causas das pausas achadas no código: reabrir relia o histórico inteiro (até 11.600 tokens); a manutenção rodava logo após a resposta, com extração de fatos (38 a 80 s) + resumo + releitura; resumo que falhava apagava o lote mesmo assim; a persona (~950 tokens) é relida em toda conversa nova.
- 5 mudanças, uma por commit (ver seção 0.1). Testes: 123.
- Fumaça na bateria (ver 0.1). Medições de referência pendentes: `rodar_medicoes_041.bat` na tomada.

### 21/11/2026 · v0.4.0
- Releitura completa do projeto e da tentativa de 17/11 (chats.py, anexos, `qwen3.5:9b`), desfeita na restauração de 20/11. O 9B medido em 17/11: 13/14, 2,9 tok/s, 6,1 GB.
- **Por que a otimização anterior não mudou a velocidade:** a geração em CPU é limitada pela banda da RAM (canal único). Ver seção 0.
- **Achado no PC:** `ollama app.exe` (bandeja) com 4,2 GB de RAM desde 17/11; 3,0 GB livres. Reiniciado: 6,8 GB livres; leitura do prompt de 25 para 44 tok/s. A Meddie agora avisa quando ele passa de 1,5 GB.
- Medidos e descartados: 4/5 threads (sem ganho), GPU integrada via Vulkan (1,37 tok/s, 3,6x mais lenta; variável removida).
- Adotados: `qwen3.5-texto:4b` (sem projetor de imagem; respostas idênticas, -0,24 GB, carga 5 s) e janela de 16.384 (mesma velocidade, +0,29 GB). `criar_modelo_texto.bat` recria o modelo; testado (mesmo ID `5255592a973f`).
- **Conversas salvas:** `chats.py`, lista na barra lateral, gravação atômica a cada mensagem, reabertura com todas as mensagens e o contexto do modelo, importação de `.json` (continua gravando no arquivo original, decisão do usuário) e de `.md` da 0.3 (vira cópia), exportação `.json`, renomear, apagar (arquivo de fora só sai da lista). Os 4 `.md` reais de `Backup Conversas` importam com todas as mensagens (44, 58, 38 e 28).
- `power.py`: aviso de bateria na barra lateral; o Windows não suspende enquanto a Meddie trabalha (pendência 6 da 0.3).
- **Modo Pensar testado e retirado da interface:** numa conta de 2 passos o modelo raciocinou até o limite de 2.048 tokens (6.789 caracteres, 449 s) e não respondeu. O cache não quebrou. O suporte ficou no motor (`reply(think=True)`), sem botão.
- Resumo: caso J com o prompt antigo deu 2/3 (o 2º resumo perdeu "Curitiba"; resumos de 300 a 510 caracteres com detalhes inventados). Novo formato: o modelo escreve "Fatos do usuário" e "Assuntos", e o código junta os fatos com os do resumo anterior (nunca descarta). **Validação no modelo real pendente** (rodada interrompida por falta de memória).
- Testes: 106 (105 passando, 1 pulado). Teste de ponta a ponta da interface com o modelo real: 23/23 (enviar, gravar, nova conversa, reabrir e lembrar nome e gato, trocar tema, importar `.md`, apagar, importar `.json` externo e gravar nele, remover da lista sem apagar o arquivo). A 1ª rodada desse teste teve uma falha do roteiro (importou durante o preparo, quando o app corretamente recusa); corrigido o roteiro.

### 14/11/2026 · v0.3.0
- Backup da 0.2.0.
- Causa do início lento encontrada e medida: recarga do modelo + persona processada só na 1ª mensagem.
- Motor novo (`engine.py`) compartilhado por interface e avaliação.
- Aquecimento por abertura oculta, depois de descobrir que o `qwen3.5` não reaproveita cache a partir do meio do prompt.
- Nota de hora curta, guardada no histórico e enviada só quando necessária.
- Filtro de emoji por código.
- Resumo do que é esquecido; memória permanente (desligada por padrão) com validação e lista de bloqueio.
- Interface nova: barra lateral, markdown, parar, regenerar, copiar, exportar, perfis, temas, Ajustes, painel de memória.
- Modelo trocado para `qwen3.5:4b` com base na bateria.
- Bugs achados nos testes e corrigidos: resumo que puxava exemplos da persona; persona com exemplos marcados como fictícios; duas regras do avaliador.
- Fechamento (fim da tarde): resumo e extração de fatos passaram a usar prompts próprios, sem a persona. Resumo reverificado no modelo real (3/3, sem vazamento), extração reavaliada, teste de fumaça real e teste da interface com o modelo real passaram.
- A bateria deixou de ler a memória permanente do usuário na medição de início a frio.
- Os testes de configuração deixaram de exigir `config.json` igual ao padrão (ele guarda as preferências do usuário).
- O usuário ligou a memória permanente pelo app e incluiu 2 fatos à mão (16:31).

### 13/11/2026 · v0.2.0
- Modelo Qwen3 4B Instruct, persona reescrita, memória por tokens com corte em lote, janela de 8.192. Bateria: 39/39.

### 11–12/11/2026 · v0.1.x
- Primeira versão com `qwen3:0.6b`.

---

## 7. Próximos passos sugeridos

**Agora (curto)**
1. Validar o resumo novo (caso J) e, aprovado, promover a 0.4.0 para `Projetos\maddie`.
2. Usar por alguns dias com a memória permanente ligada e anotar aqui o que estranhar: fato errado, resumo estranho, demora.
3. Rodar `python avaliacao\avaliar_memoria_base.py --rep 3` na tomada, com o app fechado. Uma repetição por caso é pouco para confiar na extração.

**Melhorar (médio)**
4. (Feito na 0.4.0, falta medir) Resumo em "fatos do usuário + lista de assuntos".
5. Extração perdeu a cidade quando ela veio junto de senha e CPF: testar se o modelo descarta a conversa inteira ao ver dado sensível.
6. (Feito na 0.4.0) Impedir a suspensão do Windows enquanto a Maddie responde ou organiza a memória.
7. Corrigir a seta branca das caixas de seleção no tema escuro.
8. Segundo pente de RAM e nova medição de tok/s.

**Ampliar (longo)**
9. (Feito na 0.4.0) Várias conversas salvas na barra lateral.
13. Acesso pela internet (desenhado, não implementado): interface web servida pelo próprio notebook + Tailscale + senha, usando o mesmo motor e as mesmas conversas. Nunca expor a porta 11434.
10. Busca de fatos por relevância quando a memória permanente passar do orçamento.
11. Ler arquivos locais (txt, pdf) para conversar sobre eles.
12. Testar um modelo de 8 a 9B se a RAM aumentar.
