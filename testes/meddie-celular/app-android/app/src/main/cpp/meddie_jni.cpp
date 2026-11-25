// Meddie no celular: ponte entre o Kotlin e o llama.cpp.
//
// Regra central (a mesma medida no PC com o qwen3.5): o modelo tem camadas
// recorrentes e NAO consegue voltar atras no cache. Por isso esta ponte guarda a
// lista exata de tokens que esta no cache (g_cached) e so ACRESCENTA ao final.
// Qualquer outra mudanca exige reset() e reconstrucao (ou carregar um estado
// salvo em disco com loadState()).
//
// Textos entram e saem como bytes UTF-8 (ByteArray) porque o JNI usa "UTF-8
// modificado", que quebra emoji e outros caracteres de 4 bytes.

#include <jni.h>
#include <android/log.h>
#include <algorithm>
#include <string>
#include <vector>

#include "llama.h"
#include "ggml-backend.h"
#include "common.h"
#include "sampling.h"

#define TAG "MeddieNative"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, TAG, __VA_ARGS__)

namespace {

constexpr int N_BATCH = 512;

llama_model            * g_model = nullptr;
llama_context          * g_ctx   = nullptr;
common_sampler         * g_smpl  = nullptr;
common_params_sampling   g_sparams;
common_batch             g_gen_batch;
std::vector<llama_token> g_cached;
std::string              g_utf8_pending;
std::string              g_last_error;
int                      g_n_ctx = 0;

void log_cb(ggml_log_level level, const char * text, void *) {
    int prio = ANDROID_LOG_DEBUG;
    if (level == GGML_LOG_LEVEL_ERROR) prio = ANDROID_LOG_ERROR;
    else if (level == GGML_LOG_LEVEL_WARN) prio = ANDROID_LOG_WARN;
    else if (level == GGML_LOG_LEVEL_INFO) prio = ANDROID_LOG_INFO;
    __android_log_print(prio, "llama", "%s", text);
}

std::string bytes_to_string(JNIEnv * env, jbyteArray arr) {
    if (!arr) return {};
    const jsize n = env->GetArrayLength(arr);
    std::string s(static_cast<size_t>(n), '\0');
    if (n > 0) env->GetByteArrayRegion(arr, 0, n, reinterpret_cast<jbyte *>(&s[0]));
    return s;
}

jbyteArray string_to_bytes(JNIEnv * env, const std::string & s) {
    jbyteArray arr = env->NewByteArray(static_cast<jsize>(s.size()));
    if (!s.empty()) env->SetByteArrayRegion(arr, 0, static_cast<jsize>(s.size()),
                                            reinterpret_cast<const jbyte *>(s.data()));
    return arr;
}

// true se o texto termina numa sequencia UTF-8 completa
bool utf8_complete(const std::string & s) {
    int i = static_cast<int>(s.size()) - 1;
    int cont = 0;
    while (i >= 0 && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) { cont++; i--; }
    if (i < 0) return cont == 0;
    const unsigned char c = static_cast<unsigned char>(s[i]);
    int need = 1;
    if ((c & 0xE0) == 0xC0) need = 2;
    else if ((c & 0xF0) == 0xE0) need = 3;
    else if ((c & 0xF8) == 0xF0) need = 4;
    return cont + 1 >= need;
}

void free_sampler() {
    if (g_smpl) { common_sampler_free(g_smpl); g_smpl = nullptr; }
}

bool make_sampler() {
    free_sampler();
    g_smpl = common_sampler_init(g_model, g_sparams);
    return g_smpl != nullptr;
}

void reset_memory() {
    if (g_ctx) llama_memory_clear(llama_get_memory(g_ctx), true);
    g_cached.clear();
    g_utf8_pending.clear();
    if (g_smpl) common_sampler_reset(g_smpl);
}

// Processa tokens em lotes, continuando do fim do cache. Logits so no ultimo.
bool decode_tokens(const std::vector<llama_token> & toks) {
    if (toks.empty()) return true;
    common_batch batch(g_ctx);
    for (size_t i = 0; i < toks.size(); i += N_BATCH) {
        const size_t n = std::min(static_cast<size_t>(N_BATCH), toks.size() - i);
        batch.clear();
        const llama_pos base = static_cast<llama_pos>(g_cached.size());
        for (size_t j = 0; j < n; j++) {
            const bool last = (i + j == toks.size() - 1);
            batch.add(toks[i + j], base + static_cast<llama_pos>(j), 0, last);
        }
        const int rc = llama_process(g_ctx, LLAMA_PROCESS_TYPE_DECODE, batch.get());
        if (rc != 0) {
            g_last_error = "llama_process falhou (" + std::to_string(rc) + ")";
            LOGE("%s", g_last_error.c_str());
            reset_memory();   // estado parcial nao confiavel: o Kotlin reconstroi
            return false;
        }
        g_cached.insert(g_cached.end(), toks.begin() + i, toks.begin() + i + n);
    }
    return true;
}

} // namespace

#define JNI_FN(name) JNIEXPORT JNICALL Java_br_meddie_app_LlamaNative_##name

extern "C" {

JNIEXPORT void JNICALL Java_br_meddie_app_LlamaNative_init(JNIEnv * env, jobject, jstring jdir) {
    llama_log_set(log_cb, nullptr);
    const char * dir = env->GetStringUTFChars(jdir, nullptr);
    ggml_backend_load_all_from_path(dir);
    env->ReleaseStringUTFChars(jdir, dir);
    llama_backend_init();
}

JNIEXPORT jint JNICALL Java_br_meddie_app_LlamaNative_load(JNIEnv * env, jobject, jstring jpath,
                                                           jint n_ctx, jint threads, jint threads_batch) {
    if (g_ctx || g_model) { g_last_error = "modelo ja carregado"; return 1; }
    const char * path = env->GetStringUTFChars(jpath, nullptr);
    llama_model_params mp = llama_model_default_params();
    mp.n_gpu_layers = 0;
    g_model = llama_model_load_from_file(path, mp);
    env->ReleaseStringUTFChars(jpath, path);
    if (!g_model) { g_last_error = "nao consegui abrir o modelo"; return 2; }

    llama_context_params cp = llama_context_default_params();
    cp.n_ctx           = static_cast<uint32_t>(n_ctx);
    cp.n_batch         = N_BATCH;
    cp.n_ubatch        = N_BATCH;
    cp.n_seq_max       = 1;
    cp.n_threads       = threads;
    cp.n_threads_batch = threads_batch;
    g_ctx = llama_init_from_model(g_model, cp);
    if (!g_ctx) {
        g_last_error = "sem memoria para o contexto";
        llama_model_free(g_model); g_model = nullptr;
        return 3;
    }
    g_n_ctx = static_cast<int>(llama_n_ctx(g_ctx));
    g_gen_batch = common_batch(g_ctx);

    // mesmos parametros do config.json do PC (temperatura 0,7, top_p 0,8, top_k 20)
    g_sparams.temp  = 0.7f;
    g_sparams.top_p = 0.8f;
    g_sparams.top_k = 20;
    g_sparams.min_p = 0.0f;
    if (!make_sampler()) { g_last_error = "falha no amostrador"; return 4; }
    g_cached.clear();
    LOGI("modelo carregado: n_ctx=%d threads=%d/%d", g_n_ctx, threads, threads_batch);
    return 0;
}

JNIEXPORT void JNICALL Java_br_meddie_app_LlamaNative_setThreads(JNIEnv *, jobject, jint t, jint tb) {
    if (g_ctx) llama_set_n_threads(g_ctx, t, tb);
}

JNIEXPORT void JNICALL Java_br_meddie_app_LlamaNative_setSampling(JNIEnv *, jobject, jfloat temp,
                                                                  jfloat top_p, jint top_k) {
    g_sparams.temp = temp; g_sparams.top_p = top_p; g_sparams.top_k = top_k;
    if (g_model) make_sampler();
}

JNIEXPORT void JNICALL Java_br_meddie_app_LlamaNative_reset(JNIEnv *, jobject) {
    reset_memory();
}

// Acrescenta texto ao fim do cache. Devolve quantos tokens leu, ou negativo em erro.
JNIEXPORT jint JNICALL Java_br_meddie_app_LlamaNative_append(JNIEnv * env, jobject, jbyteArray jtext) {
    if (!g_ctx) { g_last_error = "modelo nao carregado"; return -1; }
    const std::string text = bytes_to_string(env, jtext);
    const auto toks = common_tokenize(g_ctx, text, /*add_special*/ false, /*parse_special*/ true);
    if (static_cast<int>(g_cached.size() + toks.size()) > g_n_ctx - 4) {
        g_last_error = "nao cabe no contexto";
        return -2;
    }
    g_utf8_pending.clear();
    if (!decode_tokens(toks)) return -3;
    return static_cast<jint>(toks.size());
}

// Proximo pedaco da resposta. null = fim (token de fim, contexto cheio ou erro).
// Array vazio = token no meio de um caractere UTF-8 (chamar de novo).
JNIEXPORT jbyteArray JNICALL Java_br_meddie_app_LlamaNative_next(JNIEnv * env, jobject) {
    if (!g_ctx || !g_smpl) return nullptr;
    if (static_cast<int>(g_cached.size()) >= g_n_ctx - 4) { g_last_error = "contexto cheio"; return nullptr; }

    const llama_token id = common_sampler_sample(g_smpl, g_ctx, -1);
    common_sampler_accept(g_smpl, id, true);
    // O token de fim NAO entra no cache: a proxima mensagem comeca com "<|im_end|>",
    // que vira exatamente esse token. Assim o cache continua sendo prefixo exato.
    if (llama_vocab_is_eog(llama_model_get_vocab(g_model), id)) return nullptr;

    g_gen_batch.clear();
    g_gen_batch.add(id, static_cast<llama_pos>(g_cached.size()), 0, true);
    const int rc = llama_process(g_ctx, LLAMA_PROCESS_TYPE_DECODE, g_gen_batch.get());
    if (rc != 0) {
        g_last_error = "llama_process falhou na geracao (" + std::to_string(rc) + ")";
        reset_memory();
        return nullptr;
    }
    g_cached.push_back(id);

    g_utf8_pending += common_token_to_piece(g_ctx, id, /*special*/ false);
    if (!utf8_complete(g_utf8_pending)) return env->NewByteArray(0);
    jbyteArray out = string_to_bytes(env, g_utf8_pending);
    g_utf8_pending.clear();
    return out;
}

JNIEXPORT jint JNICALL Java_br_meddie_app_LlamaNative_countTokens(JNIEnv * env, jobject, jbyteArray jtext) {
    if (!g_model) return -1;
    const std::string text = bytes_to_string(env, jtext);
    return static_cast<jint>(common_tokenize(llama_model_get_vocab(g_model), text, false, true).size());
}

JNIEXPORT jint JNICALL Java_br_meddie_app_LlamaNative_nCached(JNIEnv *, jobject) {
    return static_cast<jint>(g_cached.size());
}

JNIEXPORT jint JNICALL Java_br_meddie_app_LlamaNative_nCtx(JNIEnv *, jobject) {
    return g_n_ctx;
}

JNIEXPORT jboolean JNICALL Java_br_meddie_app_LlamaNative_saveState(JNIEnv * env, jobject, jstring jpath) {
    if (!g_ctx || g_cached.empty()) return JNI_FALSE;
    const char * path = env->GetStringUTFChars(jpath, nullptr);
    const bool ok = llama_state_save_file(g_ctx, path, g_cached.data(), g_cached.size());
    env->ReleaseStringUTFChars(jpath, path);
    if (!ok) g_last_error = "falha ao gravar estado";
    return ok ? JNI_TRUE : JNI_FALSE;
}

// Substitui o cache pelo estado salvo. Devolve o nº de tokens, ou -1.
JNIEXPORT jint JNICALL Java_br_meddie_app_LlamaNative_loadState(JNIEnv * env, jobject, jstring jpath) {
    if (!g_ctx) return -1;
    reset_memory();
    std::vector<llama_token> buf(static_cast<size_t>(g_n_ctx));
    size_t n = 0;
    const char * path = env->GetStringUTFChars(jpath, nullptr);
    const bool ok = llama_state_load_file(g_ctx, path, buf.data(), buf.size(), &n);
    env->ReleaseStringUTFChars(jpath, path);
    if (!ok) {
        g_last_error = "estado salvo invalido";
        reset_memory();
        return -1;
    }
    buf.resize(n);
    g_cached = std::move(buf);
    return static_cast<jint>(n);
}

JNIEXPORT jstring JNICALL Java_br_meddie_app_LlamaNative_systemInfo(JNIEnv * env, jobject) {
    std::string s = llama_print_system_info();
    if (g_model) {
        char desc[256];
        llama_model_desc(g_model, desc, sizeof(desc));
        s = std::string(desc) + "\n" + s;
    }
    for (auto & ch : s) if (static_cast<unsigned char>(ch) >= 0x80) ch = '?';
    return env->NewStringUTF(s.c_str());
}

JNIEXPORT jstring JNICALL Java_br_meddie_app_LlamaNative_lastError(JNIEnv * env, jobject) {
    std::string s = g_last_error;
    for (auto & ch : s) if (static_cast<unsigned char>(ch) >= 0x80) ch = '?';
    return env->NewStringUTF(s.c_str());
}

JNIEXPORT void JNICALL Java_br_meddie_app_LlamaNative_unload(JNIEnv *, jobject) {
    free_sampler();
    g_gen_batch = common_batch();
    g_cached.clear();
    if (g_ctx)   { llama_free(g_ctx);         g_ctx = nullptr; }
    if (g_model) { llama_model_free(g_model); g_model = nullptr; }
    g_n_ctx = 0;
}

} // extern "C"
