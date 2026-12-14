# Meddie 0.4.5 · instalação, componentes e licenças

Referência de 14/12/2026. As versões abaixo vêm dos metadados do ambiente local com CPython 3.13.17 x64 no Windows. São uma base de reprodução. A disponibilidade de cada pacote para Linux e a instalação limpa em outra máquina precisam de validação.

## Iniciar ou instalar

Para conversar por texto, use `iniciar_maddie.bat` ou `bash iniciar_maddie_linux.sh`. Eles preferem o Python da `.venv` local e usam o Python do sistema se o executável local estiver ausente. Eles não instalam pacotes, não fazem download de modelos e não esperam pelo Ollama. A interface precisa do Tkinter. Para gerar respostas, prepare o Ollama e o modelo de texto indicados no README.

| Recurso | Windows | Linux |
|---|---|---|
| Voz, modelos locais e suavização dos olhos | `instalar_opcionais.bat`, tecla **V** | `bash instalar_opcionais_linux.sh voz` |
| Servidor MCP por stdio | `instalar_opcionais.bat`, tecla **M** | `bash instalar_opcionais_linux.sh mcp` |
| Ambos, leitor de PDF e psutil | `instalar_opcionais.bat`, tecla **T** | `bash instalar_opcionais_linux.sh todos` |
| Sair sem instalar | Tecla **S** | Omita o argumento para exibir a ajuda |

Use Python 3.12 ou 3.13 de 64 bits para os perfis com voz. O limite vem das versões selecionadas de NumPy, PyAV e kokoro-onnx. O perfil exclusivo de MCP aceita Python 3.11 ou superior, conforme as dependências fixadas. No Linux é necessário dispor do Tkinter e de venv para o mesmo Python. Em Debian/Ubuntu, confira os pacotes `python3-tk`, `python3-venv` e `libportaudio2`. No Windows, use o instalador de [Python](https://www.python.org/downloads/windows/) com Tcl/Tk. Se houver erro de DLL ao carregar a inferência, confira o [Visual C++ Redistributable x64](https://learn.microsoft.com/pt-br/cpp/windows/latest-supported-vc-redist) e a arquitetura do Python.

A instalação é explícita e exige internet. O instalador cria ou reaproveita `.venv` na pasta da versão, instala o perfil escolhido e executa `pip check`. O perfil de voz chama `instalar_modelos.py` para obter os três tamanhos do Whisper, Helena e os arquivos do Kokoro em `models/`. O instalador de voz não instala o idioma do Windows, o Ollama, o modelo de texto ou clientes externos.

Os clientes MCP iniciados à parte precisam usar o Python dessa `.venv` e apontar para `mcp_meddie.py` na pasta da versão. Os exemplos `.codex/config.toml` e `.mcp.json` usam `python`. Se o cliente não herdar o ambiente, configure o caminho absoluto do interpretador no próprio cliente. O perfil MCP não aciona o Codex nem autoriza envio de contexto.

### Falha e recuperação

- Se faltar áudio, use a interface de texto. Confira o dispositivo de entrada, a permissão de microfone e a saída de som. Maria depende de uma voz SAPI instalada no Windows.
- Se faltar um modelo de voz, execute novamente o perfil V ou `voz`. O instalador compara o SHA-256 com os valores do código ou de `modelos.sha256.json` e reaproveita os arquivos válidos. Em caso de divergência persistente, verifique a origem antes de prosseguir. Preserve esse manifesto junto com o instalador.
- Para verificar dependências instaladas, execute `.venv\Scripts\python.exe -m pip check` no Windows ou `.venv/bin/python -m pip check` no Linux. Esse teste verifica as declarações de dependência. Microfone, DLLs, síntese e reprodução requerem testes funcionais.
- Se o ambiente estiver quebrado ou vier de outro computador, feche a Meddie e renomeie apenas a pasta `.venv` dessa versão para um nome livre. Reabra em texto com o Python do sistema ou refaça a instalação opcional. Preserve as configurações, o histórico e `models/`. Para reverter, feche o programa, guarde o novo ambiente com outro nome e restaure o nome original da pasta anterior.

## De onde vêm os modelos e as vozes

| Componente | Origem e declaração do autor | Observações |
|---|---|---|
| Texto | [Ollama](https://github.com/ollama/ollama) · MIT. [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) · Apache-2.0 | `qwen3.5-texto:4b` é o nome local criado pelos scripts de texto a partir de `qwen3.5:4b`. Essas dependências ficam fora do pip. |
| Transcrição | [Whisper](https://github.com/openai/whisper) e conversões [Tiny](https://huggingface.co/Systran/faster-whisper-tiny), [Base](https://huggingface.co/Systran/faster-whisper-base) e [Small](https://huggingface.co/Systran/faster-whisper-small) · MIT | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) usa CTranslate2. Os três modelos ficam em pastas separadas. |
| Detecção de fala | [Silero VAD](https://github.com/snakers4/silero-vad) · MIT | Modelo ONNX fornecido por faster-whisper. A integração usa a cópia incluída no pacote. |
| Helena | [pt_BR-helena-medium](https://huggingface.co/brunodbarros/piper-tts-pt_BR-helena-medium) · MIT, conforme a ficha do modelo | Motor [Piper](https://github.com/OHF-Voice/piper1-gpl) · GPL-3.0-or-later. O modelo e o motor têm licenças distintas. |
| Dora | [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) · Apache-2.0, com créditos de dados na ficha do modelo | [Arquivos ONNX v1.0](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0), quantização INT8 e `pf_dora` do banco `voices-v1.0.bin`. [Adaptador Python](https://github.com/thewh1teagle/kokoro-onnx) · MIT. Confirmar os termos do banco de vozes antes de redistribuí-lo. |
| Microsoft Maria | [Termos de licença do Windows](https://www.microsoft.com/useterms) | Recurso do sistema via SAPI. Disponível somente se a voz estiver instalada e acessível a SAPI. O instalador não distribui essa voz. |

### Bibliotecas nativas

- [PortAudio V19](https://portaudio.com/license.html) tem licença MIT. O pacote sounddevice usa PortAudio para captura e reprodução.
- [eSpeak NG](https://github.com/espeak-ng/espeak-ng#license-information) declara GPL-3.0-or-later e avisos adicionais. A licença MIT do [espeakng-loader](https://github.com/thewh1teagle/espeakng-loader) refere-se ao carregador. [Phonemizer](https://github.com/bootphon/phonemizer) usa GPLv3 ou posterior.
- O PyAV pode incluir bibliotecas [FFmpeg](https://ffmpeg.org/legal.html). Confira as opções de compilação e os avisos dos binários usados antes de distribuir uma cópia.
- A instalação por perfil baixa componentes de terceiros. Antes de empacotar um executável, revise os termos de cada modelo, banco de vozes, biblioteca e binário, especialmente GPL, atribuições e disponibilidade de código-fonte. Este inventário não concede autorização de redistribuição.

## Pacotes Python do ambiente de referência

`requirements.txt` cobre o texto sem dependências pip. Os perfis `requirements-voz.txt`, `requirements-mcp.txt` e `requirements-opcionais.txt` fixam as dependências diretas. `requirements-constraints.txt` fixa as versões transitivas observadas e condiciona pywin32 ao Windows. Outros sistemas podem resolver dependências adicionais. O conjunto fixa versões, sem hashes individuais dos pacotes pip. O manifesto SHA-256 cobre os arquivos de modelos de voz e não equivale a uma assinatura do autor.

Os links da tabela identificam cada versão no PyPI. As declarações vêm dos metadados locais e, quando ausentes, dos repositórios citados acima. Para redistribuição confira também os arquivos de licença em `*.dist-info` e os avisos de cada dependência nativa.

| Pacote | Versão | Licença declarada |
|---|---:|---|
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT |
| [anyio](https://pypi.org/project/anyio/4.16.0/) | 4.16.0 | MIT |
| [attrs](https://pypi.org/project/attrs/26.1.0/) | 26.1.0 | MIT |
| [av](https://pypi.org/project/av/19.1.0/) | 19.1.0 | BSD-3-Clause |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause |
| [cloudpickle](https://pypi.org/project/cloudpickle/3.1.3/) | 3.1.3 | BSD-3-Clause |
| [colorama](https://pypi.org/project/colorama/0.4.6/) | 0.4.6 | BSD |
| [cryptography](https://pypi.org/project/cryptography/51.0.1/) | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| [ctranslate2](https://pypi.org/project/ctranslate2/4.9.3/) | 4.9.3 | MIT |
| [dlinfo](https://pypi.org/project/dlinfo/2.0.0/) | 2.0.0 | MIT |
| [espeakng-loader](https://pypi.org/project/espeakng-loader/0.2.4/) | 0.2.4 | MIT, carregador |
| [faster-whisper](https://pypi.org/project/faster-whisper/1.2.1/) | 1.2.1 | MIT |
| [filelock](https://pypi.org/project/filelock/4.6.0/) | 4.6.0 | MIT |
| [flatbuffers](https://pypi.org/project/flatbuffers/26.12.11/) | 26.12.11 | Apache 2.0 |
| [fsspec](https://pypi.org/project/fsspec/2026.9.0/) | 2026.9.0 | BSD-3-Clause |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT |
| [hf-xet](https://pypi.org/project/hf-xet/1.8.2/) | 1.8.2 | Apache-2.0 |
| [httpcore2](https://pypi.org/project/httpcore2/2.18.1/) | 2.18.1 | BSD-3-Clause |
| [httpx2](https://pypi.org/project/httpx2/2.18.1/) | 2.18.1 | BSD-3-Clause |
| [huggingface_hub](https://pypi.org/project/huggingface_hub/2.7.0/) | 2.7.0 | Apache-2.0 |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | BSD-3-Clause |
| [joblib](https://pypi.org/project/joblib/1.6.0/) | 1.6.0 | BSD-3-Clause |
| [jsonschema](https://pypi.org/project/jsonschema/4.26.0/) | 4.26.0 | MIT |
| [jsonschema-specifications](https://pypi.org/project/jsonschema-specifications/2025.9.1/) | 2025.9.1 | MIT |
| [kokoro-onnx](https://pypi.org/project/kokoro-onnx/0.6.1/) | 0.6.1 | MIT, adaptador |
| [mcp](https://pypi.org/project/mcp/2.3.0/) | 2.3.0 | MIT |
| [mcp-types](https://pypi.org/project/mcp-types/2.3.0/) | 2.3.0 | MIT |
| [numpy](https://pypi.org/project/numpy/2.5.4/) | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [onnxruntime](https://pypi.org/project/onnxruntime/1.32.0/) | 1.32.0 | MIT License |
| [opentelemetry-api](https://pypi.org/project/opentelemetry-api/1.46.1/) | 1.46.1 | Apache-2.0 |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [pathvalidate](https://pypi.org/project/pathvalidate/3.3.1/) | 3.3.1 | MIT License |
| [phonemizer](https://pypi.org/project/phonemizer/3.6.0/) | 3.6.0 | GPL-3.0-or-later |
| [pillow](https://pypi.org/project/pillow/13.0.0/) | 13.0.0 | MIT-CMU |
| [pip](https://pypi.org/project/pip/26.2.2/) | 26.2.2 | MIT |
| [piper-tts](https://pypi.org/project/piper-tts/1.9.1/) | 1.9.1 | GPL-3.0-or-later |
| [protobuf](https://pypi.org/project/protobuf/7.37.0/) | 7.37.0 | BSD-3-Clause |
| [psutil](https://pypi.org/project/psutil/7.2.2/) | 7.2.2 | BSD-3-Clause |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |
| [pydantic](https://pypi.org/project/pydantic/2.14.4/) | 2.14.4 | MIT |
| [pydantic_core](https://pypi.org/project/pydantic_core/2.50.5/) | 2.50.5 | MIT |
| [PyJWT](https://pypi.org/project/PyJWT/2.15.1/) | 2.15.1 | MIT |
| [pypdf](https://pypi.org/project/pypdf/7.4.0/) | 7.4.0 | BSD-3-Clause |
| [python-multipart](https://pypi.org/project/python-multipart/0.0.34/) | 0.0.34 | Apache-2.0 |
| [pywin32](https://pypi.org/project/pywin32/312/) | 312 | PSF |
| [PyYAML](https://pypi.org/project/PyYAML/6.0.4/) | 6.0.4 | MIT |
| [referencing](https://pypi.org/project/referencing/0.37.0/) | 0.37.0 | MIT |
| [rpds-py](https://pypi.org/project/rpds-py/2026.9.1/) | 2026.9.1 | MIT |
| [sounddevice](https://pypi.org/project/sounddevice/0.5.6/) | 0.5.6 | MIT |
| [sse-starlette](https://pypi.org/project/sse-starlette/3.8.0/) | 3.8.0 | BSD-3-Clause |
| [starlette](https://pypi.org/project/starlette/1.10.0/) | 1.10.0 | BSD-3-Clause |
| [tokenizers](https://pypi.org/project/tokenizers/0.23.3/) | 0.23.3 | Apache-2.0 |
| [tqdm](https://pypi.org/project/tqdm/4.70.1/) | 4.70.1 | MPL-2.0 AND MIT |
| [truststore](https://pypi.org/project/truststore/0.10.5/) | 0.10.5 | MIT |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.5/) | 0.4.5 | MIT |
| [typing_extensions](https://pypi.org/project/typing_extensions/4.16.0/) | 4.16.0 | PSF-2.0 |
| [uvicorn](https://pypi.org/project/uvicorn/0.57.0/) | 0.57.0 | BSD-3-Clause |

O pip é o instalador do ambiente. Sua versão na tabela é informativa e os perfis não o atualizam automaticamente.
