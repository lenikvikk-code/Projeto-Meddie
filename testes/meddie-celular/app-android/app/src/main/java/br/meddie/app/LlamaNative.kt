package br.meddie.app

/**
 * Ponte para o llama.cpp (src/main/cpp/meddie_jni.cpp).
 * NUNCA chamar de duas threads ao mesmo tempo: o ViewModel usa uma thread única.
 */
object LlamaNative {
    init { System.loadLibrary("meddie") }

    external fun init(nativeLibDir: String)
    /** 0 = ok. */
    external fun load(path: String, nCtx: Int, threads: Int, threadsBatch: Int): Int
    external fun setThreads(threads: Int, threadsBatch: Int)
    external fun setSampling(temp: Float, topP: Float, topK: Int)
    external fun reset()
    /** Tokens lidos (>= 0) ou erro (< 0: -2 não cabe, -3 falha). */
    external fun append(text: ByteArray): Int
    /** null = fim; vazio = meio de caractere. */
    external fun next(): ByteArray?
    external fun countTokens(text: ByteArray): Int
    external fun nCached(): Int
    external fun nCtx(): Int
    external fun saveState(path: String): Boolean
    /** Tokens restaurados, ou -1. */
    external fun loadState(path: String): Int
    external fun systemInfo(): String
    external fun lastError(): String
    external fun unload()

    fun append(text: String) = append(text.toByteArray(Charsets.UTF_8))
    fun countTokens(text: String) = countTokens(text.toByteArray(Charsets.UTF_8))
}
