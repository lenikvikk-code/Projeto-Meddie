# Meddie 0.4.4 · Windows e Linux

## Executar no Linux

Requisitos: Python 3.10+, Tkinter, Ollama e o modelo configurado. No Debian/Ubuntu:

```bash
sudo apt install python3 python3-venv python3-tk
```

No Fedora:

```bash
sudo dnf install python3 python3-tkinter
```

Para colar imagens da área de transferência no Linux, instale também `xclip` ou
`xsel` no X11, ou `wl-clipboard` no Wayland.

Instale o Ollama e baixe o modelo base. Para criar o modelo de texto usado por padrão:

```bash
ollama pull qwen3.5:4b
chmod +x iniciar_maddie_linux.sh executar_testes_linux.sh criar_modelo_texto_linux.sh
./criar_modelo_texto_linux.sh
./iniciar_maddie_linux.sh
```

O lançador cria `.venv`, instala `requirements.txt` e inicia `ollama serve` em segundo plano se a API local ainda não estiver disponível. Se não quiser criar `qwen3.5-texto:4b`, escolha `qwen3.5:4b` em Ajustes. Rode os testes locais com `./executar_testes_linux.sh`.

No Linux, a bandeja e o atalho global `Ctrl+Alt+M` (específicos do Windows) não são usados. Fechar a janela encerra o app; o monitoramento de documentos e os avisos na conversa funcionam enquanto a janela estiver aberta. Para abrir pastas, é necessário ter `xdg-open` disponível.

## Executar no Windows

Instale Python 3.10+, Tkinter e Ollama. Uma vez, instale os leitores de documentos com `python -m pip install -r requirements.txt`. Execute `criar_modelo_texto.bat` para criar o modelo local e depois `iniciar_maddie.bat`. Os lançadores `.bat` e os recursos de bandeja/atalho do Windows continuam disponíveis.

## Codex direto e Central MCP

Requisitos: Codex CLI no PATH, login pelo ChatGPT e SDK instalado com `python -m pip install -r requirements-mcp.txt`. Abra a Meddie, escolha Central MCP, aprove uma tarefa para Codex e, em Pareceres, clique em **Executar no Codex**. A sessão roda em segundo plano e devolve o texto via MCP.

# Meddie I.A. 0.4.3 · Central MCP local

## Comparar Codex e Claude Code

1. Abra `iniciar_maddie.bat` e clique em **Central MCP**. Na aba **Obsidian**,
   a pesquisa usa FTS5 em memória, somente nos arquivos Markdown do primeiro nível
   de `~/Obsidian/Lenik/Projetos/Meddie` (ou no caminho definido por
   `MEDDIE_OBSIDIAN_DIR`). Mostra arquivo e linha,
   pula o cabeçalho YAML e funciona sem Ollama.
2. Selecione só os trechos relevantes e use **Adicionar trecho ao rascunho**.
   Na aba **Nova tarefa**, revise o título, o pedido, o contexto e o destino.
   Aprovar disponibiliza uma cópia desse texto para o cliente escolhido.
3. No clone, entre em `testes/meddie-0.4.4` e inicie cada cliente a partir desse diretório de trabalho. Os comandos MCP resolvem `mcp_meddie.py` em relação a ele. Ela traz
   `.codex/config.toml` e `.mcp.json` locais para o servidor `meddie`.
   Confirme as ferramentas em `/mcp` em cada cliente. O adaptador usa o
   SDK Python `mcp` 2.x. Se faltar no Python que roda o comando, instale
   `python -m pip install -r requirements-mcp.txt` (Linux: use `python3` ou
   `.venv/bin/python`, conforme a instalação).
4. Nos clientes, peça: **“Liste as tarefas da Meddie via MCP, leia o contexto
   aprovado da tarefa [ID] e registre seu parecer pelo MCP da Meddie.”**
   A aba **Pareceres** mostra os resultados lado a lado. Use **Atualizar** ou
   abra o aviso quando chegar um parecer.

O MCP lista tarefas, entrega o contexto explicitamente aprovado e registra
resultados. As ferramentas não acessam o cofre, a memória pessoal, os chats nem
um caminho de arquivo passado pelo agente. O app guarda a caixa em
`central.sqlite3` nesta pasta, separada das instalações anteriores.
Revogar tira a tarefa do MCP e impede novas consultas, mas não recolhe
texto que o cliente já leu. Ao usar modelos remotos, o contexto aprovado
pode sair do PC. A aprovação é feita na janela da Meddie.

O protótipo usa dois processos stdio e um banco SQLite comum. No Linux, ajuste o campo
`command` dos arquivos de configuração MCP para `python3` ou para o caminho absoluto
de `.venv/bin/python`; no Windows, mantenha `python`. O campo
`--cliente` identifica cada adaptador pela configuração local. Ele não autentica
outros programas que já tenham acesso aos arquivos do usuário no Windows.
A Meddie ainda não dispara sessões do Codex e do Claude por conta própria.

## Teste em dois minutos (Windows)

1. Execute **`iniciar_maddie.bat`**. Esta é uma instalação separada com a persona
   da 0.4.1. Ela começa sem conversas e com memória permanente desligada.
2. Na barra lateral, abra **Documentos** e escolha uma pasta local vazia ou de teste.
   A Meddie avisa sobre arquivos novos; os que já estavam lá servem de referência.
3. Feche a janela pelo **X**. Copie `demonstracao/ata-exemplo.md` para a pasta
   monitorada. Após alguns segundos, a Meddie deve oferecer uma análise numa
   notificação do Windows. **Ctrl+Alt+M** reabre a janela de qualquer aplicativo.
4. Clique na notificação ou em **Documentos**. Escolha **Sim** para abrir o painel,
   depois **Analisar** para ler o recorte. Você pode fazer uma pergunta diferente no
   mesmo painel. Para encerrar de verdade, use **Sair da Meddie 0.4.3** no menu do ícone.

O ícone pode ficar entre os itens ocultos da bandeja. Se o Windows silenciar a
notificação, o contador **Documentos · N novos** ainda mostra os itens disponíveis.
Para mudar ou parar de monitorar, use **Escolher pasta** no menu do ícone.

O aviso funciona mesmo durante o carregamento do Ollama. A análise usa o mesmo
Ollama local que o chat e espera ele ficar disponível. O protótipo monitora um só
diretório, sem subpastas, e agrupa avisos que chegam em sequência. O painel lê um
recorte de até 3.000 caracteres. Para PDF, lê as primeiras três páginas de
arquivos de até 4 MB, com `pypdf` instalado; PDF digitalizado precisa de OCR.
TXT e Markdown funcionam com a biblioteca padrão. O painel de análise e o recorte
ficam em memória durante o uso. Confira no original os prazos, responsáveis e
referências sugeridos pelo modelo.

A escolha da pasta é gravada em `desktop.json`. Para usar outro modelo já
instalado, use **Ajustes**. O modelo padrão é `qwen3.5-texto:4b`. Ao sair do
protótipo, o modelo fica no Ollama até o prazo normal de inatividade. Isso
facilita a comparação com a 0.4.1.

Chatbot local para Windows e Linux. Interface em Tkinter e inferência via **Ollama** em `127.0.0.1`. Nenhuma mensagem sai do computador e não há dependência de serviço de IA remoto.

> Estado do projeto, histórico de decisões, medições e próximos passos: **[DIARIO_DE_BORDO.md](DIARIO_DE_BORDO.md)**.

## Requisitos
- Windows 10/11 ou Linux; 16 GB de RAM recomendados (testado só em CPU: Ryzen 5 5500U, um pente de RAM)
- Python 3.10+ com Tkinter (veja os pacotes de sistema na seção Linux)
- Ollama 0.30 ou mais novo
- `python-docx`, `python-pptx`, `PyMuPDF`, `Pillow` e `tkinterdnd2` (instalados pelo lançador Linux ou manualmente no Windows com `python -m pip install -r requirements.txt`)

## Instalar no Windows
```powershell
winget install --id Ollama.Ollama -e
ollama pull qwen3.5:4b          # cerca de 3,3 GB, uma vez
```
Depois, dois cliques em **`criar_modelo_texto.bat`**. Ele cria o `qwen3.5-texto:4b`: os mesmos pesos do `qwen3.5:4b`, sem a parte de imagem (que a Meddie não usa). Não baixa nada novo. Medido: respostas idênticas, 0,24 GB a menos de RAM e carga mais rápida. Se preferir não criar, troque o modelo em Ajustes para `qwen3.5:4b`.

## Executar
Dois cliques em **`iniciar_maddie.bat`**, ou `python main.py` para ver erros no terminal.

Ao abrir, a Meddie leva de 20 a 35 s se preparando (estado **Preparando**, na barra lateral). Você já pode digitar e enviar: a mensagem fica na fila e é respondida assim que ela estiver pronta.

**Velocidade:** use na tomada. Na bateria o Windows reduz o processador e as respostas ficam mais lentas (a barra lateral avisa). Se a Meddie avisar que o Ollama da bandeja está usando RAM demais, feche o Ollama pelo ícone da bandeja e abra de novo.

| Tecla | Ação |
|---|---|
| Enter | envia |
| Shift+Enter | quebra a linha |
| Esc | interrompe a resposta |
| Ctrl+N | nova conversa |
| Ctrl+, | ajustes |
| Ctrl + / Ctrl - | tamanho da letra |

## O que tem na tela
- **Barra lateral:** estado do modelo, aviso de bateria, botão *Nova conversa*, **lista de conversas salvas** (clique para abrir; botão direito para renomear, mostrar o arquivo ou apagar), *Importar…*, estilo da resposta (Preciso, Equilibrado, Criativo), ocupação da memória da conversa, medições da última resposta, *Memória permanente*, *Exportar conversa* e *Ajustes*.
- **Conversa:** respostas com markdown (negrito, listas, código), hora de cada mensagem (com a data, se for de outro dia) e, abaixo de cada resposta, tempo até o 1º token, velocidade e tamanho.
- **Anexos:** use *Anexar* ou arraste TXT, Markdown, CSV, JSON, PDF, DOCX, PPTX, PNG ou JPG para a conversa; ao arrastar sobre o chat, aparece **Solte para anexar** sem cobrir a barra lateral nem o campo de mensagem. Com o campo de mensagem em foco, `Ctrl+V` anexa uma imagem da área de transferência; texto continua sendo colado normalmente. PDFs são lidos página por página, sem limite fixo de páginas; textos longos são analisados em partes e consolidados antes da resposta, e páginas digitalizadas são processadas visualmente sob demanda. DOCX e slides têm texto extraído, e imagens incorporadas ao PPTX também podem ser analisadas. Cada mensagem aceita até cinco arquivos de até 20 MB cada (30 MB no total).
- **Abaixo da conversa:** *Regenerar* (refaz a última resposta) e *Copiar resposta*. Botão direito na conversa copia a seleção.
- **Enviar** vira **Parar** enquanto a Meddie escreve.

Fotos e páginas visuais são enviadas ao modelo local `qwen3.5:4b`. Se a configuração estiver usando `qwen3.5-texto:4b`, a Meddie troca temporariamente para o modelo visual e o descarrega ao terminar; se ainda não estiver instalado, rode `ollama pull qwen3.5:4b`. PDFs digitais têm todo o texto extraído e documentos extensos são resumidos por partes para caber na janela do modelo; a interface informa o progresso. Páginas digitalizadas são renderizadas e analisadas uma de cada vez. Apresentações têm o texto de cada slide extraído.

## Conversas salvas
- Cada conversa é um arquivo `.json` na pasta `conversas/`, gravado **a cada mensagem**. Fechar o app (ou ele cair) não perde a conversa.
- Ao abrir uma conversa da lista, **todas as mensagens voltam à tela** e o contexto volta ao modelo (resumo, histórico e o texto exato que ele já tinha lido). A Meddie relê o histórico antes de responder: em conversa longa isso leva alguns minutos neste notebook. Dá para escrever enquanto isso.
- **Importar…** aceita:
  - `.json` de conversa da Meddie de qualquer pasta: a conversa continua sendo **gravada no próprio arquivo**, onde ele estiver. Ele aparece na lista com `↗`. *Remover da lista* não apaga o arquivo.
  - `.md` exportado pela versão 0.3: vira uma conversa nova em `conversas/` (o `.md` não muda). Volta só o texto visível.
- **Exportar conversa** grava `.md`, `.txt` ou `.json` (cópia que reabre com contexto).
- Para não gravar nada: Ajustes > *Salvar as conversas neste computador*.

## Ajustes (botão Ajustes ou `config.json`)
| Campo | Padrão | Função |
|---|---|---|
| `model.name` | `qwen3.5:4b` | Modelo do Ollama. Modelos `*-cloud` são recusados. Recomendado: `qwen3.5-texto:4b` (ver Instalar) |
| `model.num_ctx` | `16384` | Janela de contexto. Mudar recarrega o modelo |
| `model.num_predict` | `768` | Tamanho máximo da resposta; `-1` usa o espaço restante da janela de contexto |
| `model.temperature` / `top_p` / `top_k` | `0.7` / `0.8` / `20` | Perfil Equilibrado. Preciso = 0,3/0,8; Criativo = 1,0/0,95 |
| `model.repeat_penalty` / `presence_penalty` | `null` | `null` usa o padrão do modelo |
| `model.num_thread` / `num_batch` | `null` | `null` deixa o Ollama decidir (medido: 6 threads é o melhor neste notebook). Mudar recarrega o modelo |
| `model.keep_alive` | `30m` | Tempo que o modelo fica na RAM sem uso |
| `memory.max_tokens` | `11600` | Teto do histórico (estimado como caracteres ÷ 3) |
| `memory.trim_ratio` | `0.6` | Ao estourar, esquece em lote até sobrar esta fração |
| `memory.summarize` | `true` | Resume o lote antes de esquecer |
| `base_memory.enabled` | **`false`** | Memória permanente entre conversas. **Grava em disco** |
| `base_memory.file` / `max_facts` | `memoria/memoria_base.json` / `60` | Arquivo e teto de fatos |
| `chats.save` / `chats.dir` | `true` / `conversas` | Conversas salvas em disco, a cada mensagem |
| `warm_up` | `true` | Prepara a Meddie ao abrir (1ª resposta rápida) |
| `strip_emoji` | `true` | Remove emoji da resposta, a menos que você use primeiro |
| `unload_model_on_exit` | `true` | Libera a RAM ao fechar |
| `ui.theme` / `font_size` / `show_stats` | `escuro` / `11` / `true` | Aparência |
| `ollama.host` / `port` | `127.0.0.1` / `11434` | Só aceita loopback |

## Memória e privacidade
- **Conversa:** gravada em `conversas/` (texto puro, nesta máquina), a menos que você desligue em Ajustes. Com a gravação desligada, fica só na RAM e some ao fechar.
- O texto extraído dos anexos acompanha o histórico local da conversa. As imagens não são gravadas; para regenerar uma resposta visual depois, é preciso anexá-las novamente.
- **Resumo:** quando a conversa passa do teto, as trocas mais antigas são resumidas pelo próprio modelo e o resumo substitui essas trocas no que vai ao modelo. Na tela e no arquivo, todas as mensagens continuam.
- **Memória permanente (desligada por padrão):** se você ligar, a Meddie guarda fatos duráveis sobre você em `memoria/memoria_base.json`, em texto puro. Nada entra sem validação: o trecho de origem precisa existir numa mensagem sua, e dados de saúde, finanças, documentos, senhas, endereço e contato são bloqueados. O painel *Memória permanente* mostra, edita e apaga tudo.
- A avaliação grava em `avaliacao/resultados/` apenas as conversas de teste dela.

## Testes
```powershell
python -m unittest discover -s tests -t . -v                      # 138 testes (1 pulado), sem Ollama
set MADDIE_TEST_REAL=1 && python -m unittest tests.test_real_ollama -v   # fumaça real
python avaliacao\avaliar.py                                       # bateria A–J real, cerca de 25 min
python avaliacao\avaliar.py --casos B I J --rep 1                 # só alguns casos
python avaliacao\avaliar.py --modelos qwen3.5:4b qwen3:4b-instruct-2507-q4_K_M
python avaliacao\avaliar_memoria_base.py                          # extração de fatos, cerca de 10 min
```
Ou `executar_testes.bat`. Os critérios da bateria são regex e heurísticas: "OK" significa critério atendido, não resposta boa. Leia as respostas no JSON.

## Arquitetura (resumo)
```
main.py                   entrada: carrega config + persona, abre a interface
maddie/config.py          config.json: leitura, validação, gravação, perfis
maddie/personality.py     leitura do persona.md
maddie/context.py         nota de data/hora e regra de quando ela é enviada
maddie/memory.py          memória da conversa: orçamento de tokens, corte em lote, resumo, salvar/carregar
maddie/memory_store.py    memória permanente (disco): fatos, validação, lista de bloqueio
maddie/chats.py           conversas salvas: arquivo por conversa, lista, vínculos, importação de .md
maddie/power.py           bateria, bloqueio de suspensão, RAM do Ollama da bandeja
maddie/textfilter.py      filtro de emoji em streaming
maddie/markdown_lite.py   markdown mínimo para a tela
maddie/ollama_client.py   HTTP para 127.0.0.1, streaming, métricas, erros
maddie/engine.py          motor: junta tudo acima (usado pela interface e pela avaliação)
maddie/gui.py             janela principal
maddie/dialogs.py         janelas de Ajustes e Memória permanente
criar_modelo_texto.bat    cria o qwen3.5-texto:4b a partir do qwen3.5:4b
avaliacao/                baterias reais e resultados
tests/                    testes determinísticos
estudos/                  estudo que originou a memória permanente
```
Detalhes, fluxo de uma mensagem e decisões de desempenho: [DIARIO_DE_BORDO.md](DIARIO_DE_BORDO.md).
