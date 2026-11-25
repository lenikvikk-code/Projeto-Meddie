package br.meddie.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

class PromptLogicTest {
    private fun u(id: Long, t: String) = Msg(id, Msg.USER, t, t)
    private fun a(id: Long, t: String) = Msg(id, Msg.ASSISTANT, t.trim(), t)

    @Test fun historico_e_continuacao_exata() {
        // o que vai ao cache em passos (persona, 1ª vez, resposta gerada, 2ª vez)
        // tem de ser idêntico ao histórico reconstruído de uma vez
        val passos = PromptLogic.userChunk("oi", close = false) + "Olá!" +
            PromptLogic.userChunk("tudo bem?", close = true) + "Tudo."
        val msgs = listOf(u(1, "oi"), a(2, "Olá!"), u(3, "tudo bem?"), a(4, "Tudo."))
        assertEquals(passos, PromptLogic.historyText(msgs))
    }

    @Test fun info_nao_vai_ao_modelo() {
        val msgs = listOf(u(1, "oi"), Msg(2, Msg.INFO, "aviso", ""), a(3, "Olá!"))
        assertEquals(PromptLogic.userChunk("oi", false) + "Olá!", PromptLogic.historyText(msgs))
    }

    @Test fun resposta_vazia_ainda_fecha_a_vez() {
        val msgs = listOf(u(1, "oi"), u(2, "de novo"))
        assertTrue(PromptLogic.historyText(msgs).contains("</think>\n\n<|im_end|>\n<|im_start|>user\nde novo"))
    }

    @Test fun nota_de_hora_formato() {
        val t = LocalDateTime.of(2026, 11, 24, 15, 40)
        assertEquals("[Aplicação: terça-feira, 24/11/2026, 15:40]\noi", PromptLogic.withTimeNote("oi", t))
        assertEquals("oi", PromptLogic.stripTimeNote(PromptLogic.withTimeNote("oi", t)))
    }

    @Test fun quando_vai_a_nota() {
        val z = ZoneId.of("America/Sao_Paulo")
        val base = LocalDateTime.of(2026, 11, 24, 15, 0).atZone(z).toInstant().toEpochMilli()
        assertTrue(PromptLogic.needsTimeNote("oi", null, base, z))
        assertFalse(PromptLogic.needsTimeNote("me fala de bolo", base, base + 60_000, z))
        assertTrue(PromptLogic.needsTimeNote("que horas são?", base, base + 60_000, z))
        assertTrue(PromptLogic.needsTimeNote("Amanhã eu vou", base, base + 60_000, z))   // acento removido
        assertTrue(PromptLogic.needsTimeNote("oi", base, base + 600_000, z))             // nota velha
        val noite = LocalDateTime.of(2026, 11, 24, 23, 58).atZone(z).toInstant().toEpochMilli()
        assertTrue(PromptLogic.needsTimeNote("oi", noite, noite + 180_000, z))           // virou o dia
    }

    @Test fun corte_descarta_trocas_inteiras() {
        val msgs = listOf(u(1, "a"), a(2, "b"), u(3, "c"), a(4, "d"), u(5, "e"), a(6, "f"))
        // cada mensagem "custa" 10 + 8 = 18; cabe só uma troca (36)
        val start = PromptLogic.trimStart(msgs, 0, 40) { 10 }
        assertEquals(4, start)
        assertEquals(Msg.USER, msgs[start].role)
        assertEquals(0, PromptLogic.trimStart(msgs, 0, 1000) { 10 })
    }
}
