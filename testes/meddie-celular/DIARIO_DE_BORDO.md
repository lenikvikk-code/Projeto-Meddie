# Meddie Celular · Diário de bordo

Documento vivo da versão Android da Meddie. Ao mexer, acrescente uma entrada no **Diário** e atualize o **Estado atual**.

Pasta: `C:\Users\lenik\Projetos\Meddie Celular` · Aparelho-alvo: Galaxy S23, 8 GB · Versão: **0.1.0** · 24/11/2026

---

## 1. Estado atual

| Item | Situação |
|---|---|
| APK | `app-android\app\build\outputs\apk\release\app-release.apk`, cópia em `apk\` (assinado com a chave de depuração local, só para instalar direto) |
| Modelo | o mesmo do PC: `qwen3.5:4b` Q4_K_M (2,47 GB), copiado do Ollama (`fase0\modelo\qwen3.5-4b-q4_k_m.gguf`) |
| Motor | llama.cpp `dbaf582` (24/11/2026), compilado no APK, só CPU (arm64, KleidiAI, variantes de CPU detectadas na hora) |
| Persona | `app-android\app\src\main\assets\persona.md` = persona da 0.4.1 com 2 ajustes (celular em vez de computador; texto compartilhado/notificações e rascunho de resposta) |
| Memória | só a conversa atual (separada do notebook, decisão do usuário). Sem resumo e sem memória permanente nesta versão |
| Testado no aparelho | **NÃO**. Compilado e com testes da lógica no PC; nada rodou no S23 ainda |

## 2. O que a 0.1.0 faz

**Conversa**
- Mesmo formato de prompt do PC (persona + histórico, pensamento desligado, temperatura 0,7, top_p 0,8, top_k 20, até 768 tokens por resposta).
- Nota de data e hora com a mesma regra do PC (`context.py`): 1ª mensagem, nota com mais de 10 min, virada do dia ou mensagem que fala de tempo.
- **Cache por continuação exata, controlado pelo app**: a ponte nativa guarda a lista exata de tokens no cache e só acrescenta. Qualquer divergência reconstrói.
- **Persona salva em disco** (`persona.estado`): lida uma vez, depois carregada do disco a cada abertura.
- **Conversa salva em disco ao sair do app** (`conversa.estado`): ao reabrir, volta sem reler o histórico, se nada mudou.
- Contexto cheio: descarta as trocas mais antigas inteiras até caber em metade da janela e avisa na tela ("As mensagens anteriores saíram da memória desta conversa."). Não resume.
- Tempos abaixo de cada resposta: tokens lidos e tempo, 1º token, tokens escritos e tok/s.

**Integração com o celular**
- **Notificações**: lê as que chegam (WhatsApp com as últimas 6 mensagens e o remetente). Botão "Resumir todas" e, nas que têm Responder, "Rascunhar resposta". A resposta só sai pelo botão **Enviar** do diálogo de revisão (regra 1). O que é lido fica só na memória do app.
- **Compartilhar**: qualquer texto de qualquer app > Compartilhar > Meddie.
- **Voz**: microfone (reconhecimento do sistema em pt-BR, pedindo modo offline) e "Ouvir" em cada resposta (voz do sistema).
- **Configurações rápidas**: botão "Meddie" que abre já ouvindo.
- **Gesto de assistente**: o app declara a ação ASSIST. Se o One UI a oferecer como assistente, o gesto abre a Meddie ouvindo. **Não verificado**: pode não aparecer na lista sem um VoiceInteractionService (fase 2).
- **Sem permissão de internet** no manifesto: o app não tem como enviar nada para fora.

## 3. Como instalar e medir
Ver `COMO_INSTALAR.md`.

## 4. Riscos e limitações conhecidas (0.1.0)
1. Nada foi executado no S23. Possíveis falhas na primeira abertura: biblioteca nativa que não carrega ou modelo que não abre. Se acontecer, mandar o print da tela ou o texto do erro.
2. Velocidade não medida. Estimativa pela banda da RAM: 8 a 14 tok/s na escrita, com confiança baixa. Celular esquenta e desacelera em conversa longa.
3. `qwen3.5` é híbrido (camadas recorrentes): gravar e carregar o estado pelo llama.cpp deveria funcionar, mas não foi testado no aparelho.
4. Reconhecimento de voz: o modo offline é um pedido, não uma garantia. Se o pacote pt-BR offline não estiver baixado, o serviço do Google pode usar a nuvem. Para garantir, baixe o idioma offline nas configurações de voz do Google.
5. Notificações em app instalado fora da Play Store: o Android 13+ bloqueia por padrão ("configuração restrita"). A liberação manual está explicada no app.
6. A geração roda com o app aberto. Se o Android encerrar o app no meio, a resposta se perde (a conversa salva fica).
7. Sem resumo de memória, sem memória permanente, sem regenerar ou editar mensagem.

## 5. Próximos passos
1. Instalar, medir (tempos abaixo das respostas) e anotar aqui: carga, persona a frio, persona do disco, tok/s na leitura e na escrita, queda depois de 6 respostas.
2. Se a escrita sustentada for menor que 5 tok/s: testar o 2B (precisa baixar).
3. Fase 2: VoiceInteractionService (assistente de verdade), resumo de memória no carregador, lembretes e agenda com confirmação.

---

## 6. Diário

### 24/11/2026 · 0.1.0
- Plano aprovado pelo usuário: Android nativo, modelo no aparelho, ler notificações sim (envio só com aprovação), memória separada do notebook.
- O usuário pediu o APK direto, pulando a medição da fase 0 (o kit continua em `fase0\`, e os tempos agora aparecem no próprio app).
- Ferramentas instaladas na pasta do usuário, sem mexer no sistema: `C:\Users\lenik\Android` (JDK 17, SDK 36, NDK 29.0.13113456, CMake 3.31.6, Gradle 8.14.3). Licenças do Android SDK aceitas para compilar.
- Build: `gradle testReleaseUnitTest assembleRelease` (Gradle em `C:\Users\lenik\Android\gradle-8.14.3\bin`, JAVA_HOME = `C:\Users\lenik\Android\jdk17`), 6m44s na primeira vez. 6 testes da lógica (formato do histórico, nota de hora, corte de contexto): 6/6 passando. APK de 25,9 MB, sha256 começa com `5b77ae9f4e97dbbc`. Conferido no APK: as 15 funções nativas exportadas, e toda dependência de cada `.so` está dentro do APK (incluindo `libomp.so` e `libc++_shared.so`). 7 variantes de CPU (armv8.0 a armv9.2), escolhidas na hora pelo aparelho.
- Armadilha: `local.properties` precisa de barras normais (`C:/Users/...`); com `\` o Gradle falha com "A sintaxe do nome do arquivo... está incorreta".
- Base técnica: exemplo oficial `llama.cpp/examples/llama.android` (mesmas versões de AGP, Kotlin, NDK e opções de CMake). Ponte própria (`meddie_jni.cpp`) para o cache de continuação exata e o estado em disco.
