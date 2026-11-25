# Meddie Celular (Android)

App nativo: Kotlin + Jetpack Compose, modelo rodando no aparelho via llama.cpp (JNI). Alvo: Galaxy S23 (8 GB).

| Pasta / arquivo | Conteudo |
|---|---|
| `apk/Meddie-0.1.0.apk` | APK compilado em 24/11/2026 (nao testado no aparelho) |
| `COMO_INSTALAR.md` | Passo a passo de instalacao e onde colocar o modelo |
| `app-android/` | Codigo do app |
| `fase0/` | Script de medicao no Termux (`medir.sh`) e instrucoes |
| `DIARIO_DE_BORDO.md` | Decisoes, estado e pendencias |

## Compilar

O build espera o llama.cpp ao lado de `app-android/`:

```
git clone https://github.com/ggml-org/llama.cpp testes/meddie-celular/llama.cpp
cd testes/meddie-celular/llama.cpp && git checkout dbaf582
```

Toolchain usada: JDK 17, Android SDK 36, NDK 29, Gradle 8.14.3. Criar `app-android/local.properties` com `sdk.dir=` apontando para o SDK.

O modelo (`qwen3.5-4b-q4_k_m.gguf`, ~2,5 GB) nao vai no repositorio.
