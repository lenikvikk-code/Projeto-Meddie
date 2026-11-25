package br.meddie.app

import java.security.MessageDigest
import java.text.Normalizer
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * Lógica pura do prompt (sem Android), portada da Meddie 0.4.1 do PC.
 * Testada em src/test (roda no PC com `gradle testReleaseUnitTest`).
 */
object PromptLogic {

    // ---------- formato do Qwen (ChatML), pensamento desligado ----------
    fun personaChunk(persona: String) = "<|im_start|>system\n${persona.trim()}<|im_end|>\n"

    /**
     * Abre uma vez do usuário e já deixa a vez da Meddie aberta, com o bloco de
     * pensamento vazio (equivale a think=false do Ollama).
     * [close] fecha a vez anterior da Meddie: o token de fim gerado não entra no
     * cache, então quem escreve "<|im_end|>" é a mensagem seguinte.
     */
    fun userChunk(sent: String, close: Boolean): String =
        (if (close) "<|im_end|>\n" else "") +
            "<|im_start|>user\n$sent<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"

    /** Histórico (sem a persona) no mesmo formato em que foi para o cache. */
    fun historyText(msgs: List<Msg>): String {
        val sb = StringBuilder()
        var users = 0
        for (m in msgs) {
            when (m.role) {
                Msg.USER -> { sb.append(userChunk(m.sent, close = users > 0)); users++ }
                Msg.ASSISTANT -> sb.append(m.sent)
            }
        }
        return sb.toString()
    }

    // ---------- nota de data e hora (context.py) ----------
    private val DIAS = listOf("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo")
    const val NOTE_PREFIX = "[Aplicação:"
    const val NOTE_MAX_AGE_MS = 600_000L
    private val FMT = DateTimeFormatter.ofPattern("dd/MM/yyyy, HH:mm")

    fun shortContext(now: LocalDateTime): String = "${DIAS[now.dayOfWeek.value - 1]}, ${now.format(FMT)}"

    fun withTimeNote(text: String, now: LocalDateTime): String = "$NOTE_PREFIX ${shortContext(now)}]\n$text"

    private val NOTE_RE = Regex("^\\[Aplicação:[^\\]\\n]*\\]\\n?")
    fun stripTimeNote(text: String): String = NOTE_RE.replaceFirst(text, "")

    private val TIME_WORDS = Regex(
        "\\b(horas?|horario|relogio|datas?|dias?|hoje|agora|ontem|anteontem|amanha|semanas?|mes|meses|" +
            "anos?|quando|tempo|minutos?|segundos?|manha|tarde|noite|madrugada|cedo|feriado|natal|" +
            "aniversario|idade|faltam?|prazo|desde|calendario|atrasad[oa]|" +
            "segunda|terca|quarta|quinta|sexta|sabado|domingo|" +
            "janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro|" +
            "today|now|time|date|day|tomorrow|yesterday)\\b"
    )

    fun plain(text: String): String =
        Normalizer.normalize(text.lowercase(), Normalizer.Form.NFKD).replace(Regex("\\p{Mn}+"), "")

    fun mentionsTime(text: String) = TIME_WORDS.containsMatchIn(plain(text))

    /** Mesma regra do PC: 1ª mensagem, nota velha (10 min), mudou o dia, ou a mensagem fala de tempo. */
    fun needsTimeNote(text: String, lastNoteMs: Long?, nowMs: Long, zone: ZoneId = ZoneId.systemDefault()): Boolean {
        if (lastNoteMs == null) return true
        if (kotlin.math.abs(nowMs - lastNoteMs) >= NOTE_MAX_AGE_MS) return true
        val d1 = java.time.Instant.ofEpochMilli(lastNoteMs).atZone(zone).toLocalDate()
        val d2 = java.time.Instant.ofEpochMilli(nowMs).atZone(zone).toLocalDate()
        if (d1 != d2) return true
        return mentionsTime(text)
    }

    // ---------- corte de contexto ----------
    /**
     * Índice a partir do qual o histórico volta ao modelo, descartando trocas
     * inteiras (usuário + Meddie) do começo até o total estimado caber em [budget].
     * [tokens] estima os tokens de cada mensagem.
     */
    fun trimStart(msgs: List<Msg>, from: Int, budget: Int, tokens: (Msg) -> Int): Int {
        var start = from
        var total = msgs.drop(from).sumOf { tokens(it) + 8 }
        while (total > budget && start < msgs.size) {
            // avança até o início da próxima vez do usuário
            var i = start
            total -= tokens(msgs[i]) + 8
            i++
            while (i < msgs.size && msgs[i].role != Msg.USER) { total -= tokens(msgs[i]) + 8; i++ }
            start = i
        }
        return start
    }

    fun sha256(vararg parts: String): String {
        val md = MessageDigest.getInstance("SHA-256")
        for (p in parts) { md.update(p.toByteArray(Charsets.UTF_8)); md.update(0) }
        return md.digest().joinToString("") { "%02x".format(it) }
    }
}

/** Uma mensagem. [sent] é o texto EXATO que foi para o modelo (com nota de hora, texto cru gerado). */
data class Msg(
    val id: Long,
    val role: String,
    val display: String,
    val sent: String,
    val stats: String? = null,
    val replyKey: String? = null,
) {
    companion object {
        const val USER = "user"
        const val ASSISTANT = "assistant"
        const val INFO = "info"     // aviso da aplicação: aparece na tela, não vai ao modelo
    }
}
