# Meddie I.A.

Assistente de conversa que roda 100% local. No notebook: Python + Tkinter + Ollama (modelo `qwen3.5:4b`). No celular: app Android nativo com llama.cpp.

## Estrutura

| Pasta | O que e | Estado |
|---|---|---|
| [`meddie-0.3.0/`](meddie-0.3.0) | **Versao principal** (notebook, Windows) | Em uso |
| [`testes/`](testes) | Versoes em teste e experimentos | Ver abaixo |
| [`testes/meddie-0.3.0-linux/`](testes/meddie-0.3.0-linux) | 0.3.0 com compatibilidade Linux e opcao sem limite de tokens por resposta (contribuicao externa) | Nao juntada a principal |
| [`testes/meddie-0.3.5/`](testes/meddie-0.3.5) | Ferramentas por regra (calculadora, arquivo anexado, busca BM25 de fatos), metricas sem texto | Falta bateria A-J |
| [`testes/meddie-0.4.0/`](testes/meddie-0.4.0) | Conversas salvas, aviso de bateria, modelo `qwen3.5-texto:4b`, janela 16384, resumo em listas | Falta validar caso J |
| [`testes/meddie-0.4.1/`](testes/meddie-0.4.1) | 0.4.0 + manutencao no ocio, retomada curta, resumo que falha nao apaga contexto, persona revisada | Falta medicao na tomada |
| [`testes/meddie-0.4.2/`](testes/meddie-0.4.2) | 0.4.1 + bandeja do Windows, atalho Ctrl+Alt+M, pasta monitorada sem modelo, painel de analise local | Prototipo, nao promovida |
| [`testes/meddie-0.4.3/`](testes/meddie-0.4.3) | Central MCP local para Codex e Claude Code, com contexto aprovado e pareceres por cliente | Prototipo Windows em revisao |
| [`testes/meddie-0.4.4/`](testes/meddie-0.4.4) | 0.4.3 + execucao direta no Codex a partir da aba Pareceres; Windows e Linux | Prototipo |
| [`testes/meddie-celular/`](testes/meddie-celular) | App Android (Kotlin/Compose + llama.cpp). APK 0.1.0 em `apk/` | Nao testado no aparelho |

Cada pasta e independente: tem o proprio `README.md`, `DIARIO_DE_BORDO.md` (historico, medicoes e pendencias) e scripts de inicio/teste.

## Rodar a versao principal (Windows)

1. Instalar o [Ollama](https://ollama.com) e baixar o modelo: `ollama pull qwen3.5:4b`
2. Entrar em `meddie-0.3.0/` e rodar `iniciar_maddie.bat`
3. Testes: `executar_testes.bat`

## Rodar o prototipo 0.4.4 no Linux

A versao 0.4.4 continua sendo um prototipo separado. Instale Python 3, `python3-venv`, Tkinter
(`python3-tk` no Debian/Ubuntu ou `python3-tkinter` no Fedora) e Ollama. Consulte
[`testes/meddie-0.4.4/README.md`](testes/meddie-0.4.4/README.md) para criar o modelo e iniciar
com `iniciar_maddie_linux.sh`; os arquivos `.bat` para Windows permanecem disponíveis.

## O que nao vai para o repositorio

Memoria pessoal (`memoria/memoria_base.json`), conversas salvas, metricas de uso, modelos `.gguf` e o codigo do llama.cpp. O app cria a memoria vazia na primeira execucao.
