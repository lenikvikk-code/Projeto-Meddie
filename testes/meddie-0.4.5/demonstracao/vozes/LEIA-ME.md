# Meddie 0.4.5 · Audição e medição local

Os três WAVs contêm o mesmo roteiro de cinco falas. A escolha final cabe a Lenik. Ouça especialmente a pronúncia do nome, a ironia na segunda frase e a clareza dos valores na terceira. O volume de pico foi ajustado a 90% e os trechos foram separados por 450 ms de silêncio. As amostras usam áudio sintético local, sem captação do microfone.

## Roteiro de audição

1. Bom dia, Lenik. Dormiu bem ou vamos precisar negociar com o café?
2. Ah, claro. Porque aparentemente descansar seria fácil demais para você.
3. Encontrei uma diferença de dois mil e quatrocentos reais entre os dois levantamentos.
4. Lenik, tem uma inconsistência aqui. Acho melhor conferir antes de continuar.
5. Talvez você esteja tentando resolver duas coisas diferentes ao mesmo tempo.

## Síntese no Acer Aspire A515-45 em 14/12/2026

A primeira frase inclui criação do sintetizador e geração do áudio em memória. A mediana quente é a das outras quatro frases. Os tempos excluem reprodução. O teste foi sequencial, com duas threads de inferência para os sintetizadores ONNX.

| Amostra | Mecanismo | Taxa | Duração WAV | Primeira frase com carga | Mediana quente |
|---|---|---:|---:|---:|---:|
| Maria | Microsoft Maria Desktop no Windows | 22.050 Hz | 38,481 s | 1,592 s | 0,114 s |
| Helena | Piper pt_BR-helena-medium | 22.050 Hz | 24,869 s | 4,552 s | 0,407 s |
| Dora | Kokoro 82M INT8, pf_dora | 24.000 Hz | 24,456 s | 5,461 s | 4,122 s |

O tempo de geração mais curto foi o da Maria. Helena preparou as quatro frases seguintes em menos de meio segundo cada. Dora exige mais CPU e a medição inclui uma frase que levou 4,365 s para sintetizar. A naturalidade, a expressividade e a reprodução nos alto-falantes permanecem para avaliação humana.

## Transcrição em CPU

A avaliação usou Faster Whisper 1.2.1, INT8, quatro threads, um trabalhador, idioma português e busca de uma hipótese. Cada modelo transcreveu os três WAVs inteiros e os primeiros cinco segundos de cada um. Para os três clipes por modelo, o p90 pelo posto superior coincide com o máximo. Excluem-se a carga do reconhecedor e a detecção de fim da fala. Os primeiros cinco segundos da Maria contêm parte da primeira frase. As pausas dos arquivos podem variar. A atividade simultânea de outros processos ficou sem controle, então as diferenças devem ser reavaliadas sob carga homogênea.

| Modelo sem dica de nomes | Carga | Mínimo, n=3 | Mediana | P90 e máximo | Arquivo completo, Dora / Helena / Maria |
|---|---:|---:|---:|---:|---|
| Tiny | 0,790 s | 0,708 s | 0,716 s | 0,721 s | 1,214 / 1,229 / 1,809 s |
| Base | 0,822 s | 1,434 s | 1,522 s | 1,889 s | 2,655 / 3,002 / 3,695 s |
| Small | 4,197 s | 4,019 s | 4,425 s | 5,702 s | 7,410 / 11,322 / 9,880 s |

O Tiny transcreveu o valor de dois mil e quatrocentos como “2.4” no arquivo da Maria. Base e Small mantiveram o valor nos três WAVs. Os três modelos apresentaram erros na grafia de Lenik. Silero classificou como fala, com limiar 0,5, 85,5% das janelas em Dora e em Helena e 73,1% em Maria. Esse percentual mede ocupação, sem avaliação humana da exatidão de cada janela.

**Configuração aplicada.** O Base com a dica de vocabulário “Lenik, Meddie” acertou Lenik em 3/3 saudações e não inseriu os nomes nos três trechos finais usados como controle. A mesma bateria inicial sem dica teve 0/3 grafias corretas em Base. Com a dica, os três tempos de saudação foram 2,020 s para Dora, 2,501 s para Helena e 2,015 s para Maria. **A mediana de 2,020 s ultrapassa a meta de 2 s** nesta segunda rodada. A amostra pequena e a concorrência não controlada impedem atribuir essa diferença apenas à dica. Sem gravações reais, ruído, ecos e sotaques seguem pendentes.

## Reprodução da avaliação

No PowerShell, na pasta da versão com as dependências e os pesos locais, use o interpretador do ambiente de voz. O primeiro comando recria as amostras da pasta, os dois seguintes apenas leem os WAVs e imprimem as medidas.

```powershell
.\.venv\Scripts\python.exe avaliacao\gerar_vozes.py --threads 2
.\.venv\Scripts\python.exe avaliacao\medir_vozes.py --modo base
.\.venv\Scripts\python.exe avaliacao\medir_vozes.py --modo nomes
```

No Linux, o gerador usa Helena e Dora. Maria requer a voz instalada no Windows. Os roteiros e os comandos ficam separados do histórico pessoal. A função da aplicação recebe as amostras já convertidas em memória. O script reamostra com PyAV diretamente para contornar a incompatibilidade de `decode_audio(arquivo)` do Faster Whisper 1.2.1 com o argumento `metadata_errors` do PyAV 19.1.

Fontes dos modelos e licenças declaradas pelo distribuidor — [Helena](https://huggingface.co/brunodbarros/piper-tts-pt_BR-helena-medium), [Piper](https://github.com/OHF-Voice/piper1-gpl), [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [vozes de Kokoro](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) e [Faster Whisper](https://github.com/SYSTRAN/faster-whisper).
