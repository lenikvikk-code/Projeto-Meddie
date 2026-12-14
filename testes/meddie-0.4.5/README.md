# Instalação no Linux

Use Python 3.12 com Tkinter, Ollama e o modelo local. Execute `bash instalar_opcionais_linux.sh todos` para voz e MCP e `bash iniciar_maddie_linux.sh` para abrir. Em Voz e desempenho selecione Helena ou Dora. Maria requer Windows. Modelos, gravações, dados pessoais e ambiente virtual ficam fora do repositório.

# Meddie I.A. 0.4.5

**Versão de avaliação local para Windows.** A pasta desta versão contém ambiente Python, modelos de voz, configurações, histórico e Central independentes. O serviço Ollama e o modelo de linguagem são compartilhados com a instalação anterior. Abra uma versão de cada vez para evitar disputa pelo modelo e pelo atalho da bandeja.

[Resultados e limites](RELATORIO_045.md) · [Amostras](demonstracao/vozes/LEIA-ME.md) · [Instalação e licenças](LICENCAS.md) · Diário

## Primeira conversa neste notebook

1. Abra **iniciar_maddie.bat** com dois cliques. A janela aparece antes do Qwen. Enquanto estiver em **Preparando**, pode digitar, deixar um envio na fila, editar ou cancelar.
2. Quando aparecer **Disponível**, teste “Quanto é 18 vezes 7?” e depois “Explique como chegou ao resultado”. A primeira consulta usa a calculadora local. A segunda usa o histórico e o Qwen.
3. Clique em **Modo voz**. A primeira ativação carrega os componentes de reconhecimento. Aguarde **Microfone ativo**. Fale uma frase e deixe uma pausa de cerca de 1,2 s. A captura é por turnos. A próxima fala só começa depois de terminar o áudio e reabrir a entrada.
4. **Transcrição** mostra o texto do trecho corrente. **Interromper** ou **Esc** cancela a fala ou resposta. **Silenciar** desativa a entrada. **Voltar ao chat** fecha o microfone e mantém a conversa. Minimizar, ocultar na bandeja ou sair também encerra o modo voz.
5. Para apresentar uma ideia longa, abra **Voz e desempenho**, marque a opção de fala longa e salve. Entre em **Modo voz**, faça pausas à vontade e use **Concluir fala** ao terminar. Aos 180 s, a Meddie oferece continuar com o texto já reconhecido. O modo longo exige conclusão manual antes do limite.

O botão **Encerrar** na tela de voz fecha o programa. Com a bandeja ativa, o X da janela recolhe a Meddie. Use o menu do ícone para sair de vez. **Ctrl+Alt+M** mostra a janela quando o Windows aceita o atalho.

![Chat em teste local](demonstracao/chat.png)

![Modo voz com entrada simulada](demonstracao/olhos.png)

## Escolha de voz

Ouça Maria, Helena e Dora. Cada gravação tem as cinco falas do mesmo roteiro. **Maria é provisória** pela rapidez de síntese no Windows. Para trocar, selecione **Voz e desempenho → Voz da Meddie**. No Linux use Helena ou Dora. A identidade vocal depende da escolha de Lenik.

## Controles

| O que fazer | Onde |
|---|---|
| Conversar, criar linha, interromper | Enter, Shift+Enter, Esc |
| Nova conversa, pesquisa por título, recolher painel | Ctrl+N, Ctrl+F, Ctrl+B |
| Importar uma cópia de JSON ou Markdown | Importar, na barra lateral |
| Exportar o texto, repetir ou retomar uma resposta cortada | Exportar, Regenerar, Continuar |
| Tema, tamanho, janela de contexto, histórico, geração | Ajustes, também acessível por Ctrl+, |
| Whisper, sintetizador, pausas, detecção, threads, animação e perfis | Voz e desempenho |
| Tempos, RAM, CPU, modelo, microfone e histórico | Estilo → Diagnóstico |
| Pasta monitorada e análise de um documento | Documentos |
| Autorizar contexto, buscar trechos de notas, ver e revogar pareceres | Central MCP |

A busca agrupa títulos por data. O menu do botão direito permite abrir, renomear, localizar ou excluir uma conversa. Mensagens interrompidas podem ficar parciais. Avisos transitórios não entram no histórico.

### Configuração inicial

- O modelo `qwen3.5-texto:4b` usa 8.192 tokens, seis threads e `think=false`. A persona fica em `persona.md`. O histórico recente tem teto inicial estimado em 5.900 tokens. Para mais histórico direto, use Ajustes e selecione 16.384 e threads automáticas. O arquivo `config.referencia-16k.json` preserva a configuração de referência exata. O tempo e a precisão variam conforme carga, energia e temperatura.
- O perfil **Natural** permite 192 tokens, com 96 em voz para pedidos simples. **Rápida**, **Explicação** e **Análise** usam 96, 512 e 1.024. Pedidos explícitos de detalhe podem ampliar o limite. **Livre** respeita o valor de Ajustes, inclusive -1. Quando o servidor sinaliza corte, aparece **Continuar**.
- **Econômico** solicita 5 minutos em RAM, **Equilibrado** solicita 30, **Permanente** solicita permanência. Na bateria, com menos de 2 GiB disponíveis ou sem leitura de RAM, o permanente recua para 30 minutos. Abaixo de 1,25 GiB a aplicação solicita 5 minutos, reduz a animação e adia manutenção. São limites preventivos locais. O Ollama recebe a política na próxima chamada e decide a residência efetiva.
- O reconhecimento inicial é Whisper Base INT8 com quatro threads. A voz usa 16 kHz mono, reserva inicial de cerca de 300 ms, limiar 0,5 e espera de 250 ms após a saída. A entrada longa usa blocos de cerca de 12 s com sobreposição de 800 ms. A pausa e o limiar podem ser alterados. Reduza o limiar se a fala não for percebida. Aumente se o ruído estiver abrindo turnos.
- A resposta pode começar por frase ou aguardar o texto completo. O modo progressivo mantém a ordem. A normalização da fala não altera o texto salvo. Cálculos, data, hora, unidades e alguns comandos diretos evitam uma inferência. Pedidos ambíguos seguem para o modelo.

## Privacidade e armazenamento

**O histórico textual vem ligado.** Isso inclui a transcrição enviada no modo voz. Desative o salvamento em Ajustes para as próximas gravações. Áudio captado fica em RAM. Os três WAV distribuídos são exemplos sintéticos. Os olhos usam somente posição do cursor e relógio da animação. Não há câmera.

| Caminho nesta versão | Conteúdo |
|---|---|
| `conversas/` | Histórico local, incluindo o contexto usado para reabrir cada conversa |
| `memoria/memoria_base.json` | Fatos entre conversas se a memória permanente for habilitada. Vem desligada |
| `metricas/metricas.jsonl` | Tempos, modelo, contagens e decisões de recursos, sem texto de mensagens |
| `central.sqlite3` | Pedidos, contexto aprovado, estados e pareceres locais |
| `desktop.json` | Preferência de pasta monitorada |
| `models/` e `.venv/` | Modelos de voz e ambiente Python desta cópia |

Os arquivos locais não são criptografados pela Meddie. Desativar o salvamento não apaga arquivos anteriores. **Importar** cria uma cópia em disco mesmo com salvamento automático desligado. Um chat reaberto pode conter fatos já mencionados antes de desligar a memória. Revise a memória permanente quando usá-la. O filtro de fonte e dados sensíveis é conservador e não garante o sentido correto de toda frase.

## Central MCP

A janela local e os clientes de linha de comando usam `mcp_meddie.py` via entrada e saída padrão. A Central aceita tarefas destinadas ao Codex, Claude Code ou ambos. O chat comum não envia a conversa aos clientes. Na aba **Obsidian**, busque trechos locais se necessário. Para configurar o cofre, defina `MEDDIE_OBSIDIAN_DIR` antes de abrir a aplicação.

1. Em **Nova tarefa**, revise título, pedido, destinatário e trecho de contexto. Aprove somente o material que pretende compartilhar.
2. Em **Pareceres**, selecione a tarefa. A execução direta requer o Codex CLI instalado, disponível no PATH e autenticado com ChatGPT. Só inicie uma execução externa depois de revisar o contexto. Pode haver limites da conta. Revogar bloqueia novos acessos e não desfaz uma leitura anterior.
3. Para usar os adaptadores manualmente, abra o cliente na pasta desta versão com a configuração de projeto habilitada. As referências locais estão em `.codex/config.toml` e `.mcp.json`. Se necessário, configure como comando o Python da `.venv`, com o caminho absoluto do servidor e o argumento `--cliente codex` ou `--cliente claude`. As ferramentas são `listar_tarefas`, `ler_contexto_aprovado` e `registrar_resultado`. Feche e reabra o cliente depois de configurar.

A aprovação controla os dados expostos pelo servidor. Quem tem acesso aos arquivos locais pode abrir o SQLite. Mantenha protegido o perfil do Windows. A versão não automatiza WhatsApp, ações financeiras, mensagens externas, navegador nem acesso remoto.

## Instalação em outro ambiente e recuperação

1. Use uma pasta nova. Copie apenas fontes, documentação e configurações revisadas. Ambientes virtuais não são portáveis. Confira [dependências e licenças](LICENCAS.md) antes de redistribuir. O chat de texto precisa de Python com Tkinter, Ollama local e do modelo indicado em `config.json`.
2. Se `qwen3.5-texto:4b` ainda não existir, com o Ollama disponível execute `criar_modelo_texto.bat` ou `bash criar_modelo_texto_linux.sh`. Isso pode baixar a base Qwen3.5 4B e cria uma variante sem projetor de imagem no Ollama compartilhado. Evite recriar o modelo que já funciona neste notebook.
3. No Windows, **instalar_opcionais.bat → T** prepara voz, MCP, PDF e métricas. **V** instala só o conjunto de voz. No Linux, `bash instalar_opcionais_linux.sh todos` e depois `bash iniciar_maddie_linux.sh`. É preciso internet na primeira instalação. Os lançadores normais não instalam pacotes. Depois dos downloads, chat local e voz dispensam internet.
4. Se o ambiente quebrar, encerre a Meddie, renomeie a `.venv` com a data e execute novamente o instalador. Ele confere os modelos pelo manifesto `modelos.sha256.json`. Para restaurar configurações, use os botões de padrões ou copie `config.padrao.json` sobre `config.json` depois de guardar a configuração antiga. Para recuperar chats, importe cópias. Preserve os originais.
5. Se não houver voz, confira a permissão de microfone para aplicativos de desktop, o dispositivo padrão e a voz selecionada. Se houver retorno de áudio, aumente o intervalo pós-reprodução e teste fones. Para indisponibilidade do motor, confirme o Ollama e o modelo escolhido. A Meddie tenta iniciar o serviço local na porta padrão se estiver fora do ar.
6. Para voltar à **0.4.4**, encerre a nova versão pela bandeja e abra o lançador da instalação antiga. Nenhuma migração de histórico, conta, credencial ou banco é necessária.

## Desenvolvimento e avaliação

O núcleo `maddie/core.py` expõe `Conversation.events` com identificadores de sessão, conversa, mensagem e geração. `maddie/session_ui.py` coordena recursos e eventos para o Tk. `maddie/router.py` decide comandos inequívocos. `maddie/voice*.py` e `maddie/speech_text.py` cuidam de áudio e preparação. `maddie/eyes.py` desenha a animação. `maddie/capabilities.py` define o contrato de capacidades. Não há servidor remoto.

Execute **executar_testes.bat** para a suíte local e, opcionalmente, para a prova real do Qwen. No Linux, use `bash executar_testes_linux.sh`. O arquivo [RELATORIO_045.md](RELATORIO_045.md) detalha ensaios, comandos reproduzíveis e o que ainda depende de avaliação humana.
