package br.meddie.app

import android.app.Application
import android.content.Context
import android.net.Uri
import android.os.StatFs
import android.os.SystemClock
import android.provider.OpenableColumns
import android.speech.tts.TextToSpeech
import android.widget.Toast
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.time.LocalDateTime
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

class MeddieViewModel(app: Application) : AndroidViewModel(app) {

    enum class Status(val label: String) {
        SEM_MODELO("sem modelo"), COPIANDO("copiando o modelo"), CARREGANDO("carregando o modelo"),
        PREPARANDO("preparando"), PRONTA("pronta"), LENDO("lendo"), RESPONDENDO("respondendo"), ERRO("erro")
    }

    enum class Screen { CHAT, NOTIFS, AJUSTES }

    private val ctx: Context get() = getApplication()
    private val dir: File get() = ctx.filesDir
    private val modelFile get() = File(dir, "modelo.gguf")
    private val personaBin get() = File(dir, "persona.estado")
    private val personaMeta get() = File(dir, "persona.meta")
    private val convBin get() = File(dir, "conversa.estado")
    private val convMeta get() = File(dir, "conversa.meta")
    private val convJson get() = File(dir, "conversa.json")
    private val prefs = app.getSharedPreferences("meddie", Context.MODE_PRIVATE)

    // Todo acesso ao llama.cpp passa por esta thread única (fila natural de pedidos).
    private val native = Executors.newSingleThreadExecutor { r ->
        Thread(r, "meddie-llama").apply { priority = Thread.MAX_PRIORITY }
    }.asCoroutineDispatcher()

    // ---------- estado da tela (thread principal) ----------
    val msgs = mutableStateListOf<Msg>()
    var status by mutableStateOf(Status.SEM_MODELO); private set
    var statusDetail by mutableStateOf("")
    var copyProgress by mutableFloatStateOf(0f); private set
    var input by mutableStateOf("")
    var screen by mutableStateOf(Screen.CHAT)
    var generating by mutableStateOf(false); private set
    var replyDraft by mutableStateOf<Pair<Notif, String>?>(null)
    var focusRequests by mutableIntStateOf(0); private set
    var voiceRequests by mutableIntStateOf(0); private set
    var systemInfo by mutableStateOf("")

    // ajustes
    var threads by mutableIntStateOf(prefs.getInt("threads", 4)); private set
    var threadsBatch by mutableIntStateOf(prefs.getInt("threadsBatch", 4)); private set
    var nCtx by mutableIntStateOf(prefs.getInt("nCtx", 8192)); private set
    var showStats by mutableStateOf(prefs.getBoolean("showStats", true)); private set

    // ---------- conversa ----------
    private var ctxStart = 0              // índice em msgs a partir do qual o histórico vai ao modelo
    private var lastNoteMs: Long? = null
    private var nextId = 1L

    // ---------- só na thread nativa ----------
    private var nativeReady = false
    private var loaded = false
    /** Texto do histórico (sem persona) que está EXATAMENTE no cache; null = cache desconhecido. */
    private var cachedText: String? = null
    private var personaTokens = 0
    @Volatile private var stopRequested = false

    private val persona: String by lazy {
        ctx.assets.open("persona.md").use { it.readBytes().toString(Charsets.UTF_8) }
    }

    private var tts: TextToSpeech? = null
    private var ttsReady = false

    companion object {
        const val MAX_PREDICT = 768
    }

    init {
        loadConversation()
        tts = TextToSpeech(app) { st ->
            ttsReady = st == TextToSpeech.SUCCESS
            if (ttsReady) tts?.language = Locale.forLanguageTag("pt-BR")
        }
        if (modelFile.exists()) startModel() else status = Status.SEM_MODELO
    }

    // =====================================================================
    // Modelo
    // =====================================================================

    private suspend fun setStatus(s: Status, detail: String? = null) = withContext(Dispatchers.Main) {
        status = s
        if (detail != null) statusDetail = detail
    }

    private fun secs(ms: Long) = String.format(Locale.forLanguageTag("pt-BR"), "%.1f s", ms / 1000.0)

    fun startModel() {
        status = Status.CARREGANDO
        statusDetail = "Carregando o modelo na memória…"
        viewModelScope.launch(native) {
            try {
                if (!nativeReady) {
                    LlamaNative.init(ctx.applicationInfo.nativeLibraryDir)
                    nativeReady = true
                }
                val t0 = SystemClock.elapsedRealtime()
                val rc = LlamaNative.load(modelFile.path, nCtx, threads, threadsBatch)
                if (rc != 0) error("Falha ao carregar ($rc): ${LlamaNative.lastError()}")
                loaded = true
                cachedText = null
                personaTokens = LlamaNative.countTokens(PromptLogic.personaChunk(persona))
                val tLoad = SystemClock.elapsedRealtime() - t0
                setStatus(Status.PREPARANDO, "Modelo carregado em ${secs(tLoad)}. Preparando a conversa…")
                val t1 = SystemClock.elapsedRealtime()
                val how = ensureContext(historyText(snapshot(), msgsEnd = null))
                val tPrep = SystemClock.elapsedRealtime() - t1
                setStatus(Status.PRONTA, "Carga ${secs(tLoad)} · preparo ${secs(tPrep)} ($how)")
                val info = LlamaNative.systemInfo()
                withContext(Dispatchers.Main) { systemInfo = info }
            } catch (e: Throwable) {
                loaded = false
                setStatus(Status.ERRO, e.message ?: e.toString())
            }
        }
    }

    private fun personaSig() = PromptLogic.sha256(persona, modelFile.length().toString(), nCtx.toString())

    /** Deixa no cache só a persona (do disco, se possível). Devolve uma descrição. */
    private fun ensurePersona(): String {
        val sig = personaSig()
        if (personaBin.exists() && personaMeta.readTextOrNull() == sig &&
            LlamaNative.loadState(personaBin.path) > 0) {
            cachedText = ""
            return "persona do disco"
        }
        LlamaNative.reset()
        val t0 = SystemClock.elapsedRealtime()
        val r = LlamaNative.append(PromptLogic.personaChunk(persona))
        if (r < 0) { cachedText = null; error("Persona não cabe: ${LlamaNative.lastError()}") }
        val dt = SystemClock.elapsedRealtime() - t0
        personaMeta.delete()
        if (LlamaNative.saveState(personaBin.path)) personaMeta.writeText(sig)
        cachedText = ""
        return "persona lida: $r tok em ${secs(dt)}"
    }

    /**
     * Garante que o cache tenha persona + [desired]. Se o cache já é prefixo exato,
     * só acrescenta o que falta; senão reconstrói (estado salvo da conversa, ou
     * persona + histórico). Devolve uma descrição curta do que fez.
     */
    private fun ensureContext(desired: String): String {
        check(loaded) { "Modelo não carregado" }
        val c = cachedText
        if (c != null && desired.startsWith(c)) {
            val rest = desired.substring(c.length)
            if (rest.isEmpty()) return "cache"
            appendOrFail(rest)
            return "continuação"
        }
        val sig = PromptLogic.sha256(personaSig(), desired)
        if (desired.isNotEmpty() && convBin.exists() && convMeta.readTextOrNull() == sig &&
            LlamaNative.loadState(convBin.path) > 0) {
            cachedText = desired
            return "conversa do disco"
        }
        val how = ensurePersona()
        if (desired.isNotEmpty()) {
            appendOrFail(desired)
            return "$how + histórico relido"
        }
        return how
    }

    private fun appendOrFail(text: String) {
        val r = LlamaNative.append(text)
        if (r < 0) {
            cachedText = null
            error(LlamaNative.lastError())
        }
        cachedText = (cachedText ?: "") + text
    }

    // =====================================================================
    // Conversa
    // =====================================================================

    private suspend fun snapshot(): List<Msg> = withContext(Dispatchers.Main) { msgs.toList() }

    /** Histórico do modelo: de ctxStart até msgsEnd (exclusivo). */
    private fun historyText(list: List<Msg>, msgsEnd: Int?): String {
        val end = msgsEnd ?: list.size
        val from = ctxStart.coerceIn(0, end)
        return PromptLogic.historyText(list.subList(from, end))
    }

    fun send(raw: String? = null, replyKey: String? = null) {
        val text = (raw ?: input).trim()
        if (text.isEmpty() || generating) return
        if (raw == null) input = ""
        val nowMs = System.currentTimeMillis()
        val noted = PromptLogic.needsTimeNote(text, lastNoteMs, nowMs)
        val sent = if (noted) PromptLogic.withTimeNote(text, LocalDateTime.now()) else text
        if (noted) lastNoteMs = nowMs
        msgs.add(Msg(nextId++, Msg.USER, text, sent))
        val asst = Msg(nextId++, Msg.ASSISTANT, "", "", replyKey = replyKey)
        msgs.add(asst)
        generating = true
        stopRequested = false
        viewModelScope.launch(native) { generate(asst.id) }
    }

    fun stop() { stopRequested = true }

    private suspend fun updateMsg(id: Long, f: (Msg) -> Msg) = withContext(Dispatchers.Main) {
        val i = msgs.indexOfFirst { it.id == id }
        if (i >= 0) msgs[i] = f(msgs[i])
    }

    private suspend fun generate(asstId: Long) {
        try {
            if (!loaded) error("O modelo não está carregado (${status.label}).")
            var list = snapshot()
            var idx = list.indexOfFirst { it.id == asstId }
            var desired = historyText(list, idx)

            // Contexto cheio: descarta trocas antigas inteiras (como "trechos antigos saem da memória").
            val need = personaTokens + LlamaNative.countTokens(desired) + MAX_PREDICT
            if (need > nCtx) {
                val budget = nCtx / 2 - personaTokens
                val userIdx = idx - 1
                val newStart = PromptLogic.trimStart(list.subList(0, userIdx), ctxStart, budget) {
                    LlamaNative.countTokens(it.sent)
                }.coerceAtMost(userIdx)
                withContext(Dispatchers.Main) {
                    msgs.add(newStart, Msg(nextId++, Msg.INFO,
                        "As mensagens anteriores saíram da memória desta conversa.", ""))
                    ctxStart = newStart
                }
                list = snapshot()
                idx = list.indexOfFirst { it.id == asstId }
                desired = historyText(list, idx)
                if (personaTokens + LlamaNative.countTokens(desired) + MAX_PREDICT > nCtx)
                    error("Mensagem longa demais para o contexto de $nCtx tokens.")
            }

            setStatus(Status.LENDO)
            val t0 = SystemClock.elapsedRealtime()
            val before = LlamaNative.nCached()
            val how = ensureContext(desired)
            val afterRead = LlamaNative.nCached()
            val read = if (how == "continuação" || how == "cache") afterRead - before else afterRead
            val tRead = SystemClock.elapsedRealtime() - t0

            setStatus(Status.RESPONDENDO)
            val sb = StringBuilder()
            var produced = 0
            var tFirst = -1L
            var lastUi = 0L
            val tGen = SystemClock.elapsedRealtime()
            while (!stopRequested && produced < MAX_PREDICT) {
                val b = LlamaNative.next() ?: break
                produced++
                if (b.isEmpty()) continue
                sb.append(String(b, Charsets.UTF_8))
                val now = SystemClock.elapsedRealtime()
                if (tFirst < 0) tFirst = now - t0
                if (now - lastUi > 60) {
                    val shown = sb.toString().trim()
                    updateMsg(asstId) { it.copy(display = shown) }
                    lastUi = now
                }
            }
            val genMs = SystemClock.elapsedRealtime() - tGen
            val out = sb.toString()
            // confere se o cache tem exatamente o que achamos que tem
            if (LlamaNative.nCached() == afterRead + produced) {
                cachedText = desired + out
            } else {
                cachedText = null
            }
            val rate = if (genMs > 0) produced * 1000.0 / genMs else 0.0
            val stats = String.format(Locale.forLanguageTag("pt-BR"),
                "leu %d tok em %.1f s · 1º token %.1f s · %d tok a %.1f tok/s%s",
                read, tRead / 1000.0, (if (tFirst < 0) tRead else tFirst) / 1000.0, produced, rate,
                if (stopRequested) " · interrompida" else "")
            updateMsg(asstId) {
                it.copy(display = out.trim().ifEmpty { "(sem resposta)" }, sent = out, stats = stats)
            }
            withContext(Dispatchers.Main) { saveConversation() }
        } catch (e: Throwable) {
            cachedText = null
            updateMsg(asstId) { it.copy(display = "Erro: ${e.message ?: e}", sent = "", stats = null) }
        } finally {
            withContext(Dispatchers.Main) {
                generating = false
                if (status == Status.LENDO || status == Status.RESPONDENDO) status = Status.PRONTA
            }
        }
    }

    fun newConversation() {
        if (generating) return
        msgs.clear()
        ctxStart = 0
        lastNoteMs = null
        convBin.delete(); convMeta.delete()
        saveConversation()
        if (status == Status.PRONTA) {
            viewModelScope.launch(native) {
                try { if (loaded) ensureContext("") } catch (_: Throwable) { cachedText = null }
            }
        }
    }

    /** Chamado quando o app sai da tela: grava o cache da conversa para reabrir rápido. */
    fun saveSnapshot() {
        viewModelScope.launch(native) {
            val c = cachedText
            if (!loaded || c.isNullOrEmpty()) return@launch
            val sig = PromptLogic.sha256(personaSig(), c)
            if (convMeta.readTextOrNull() == sig && convBin.exists()) return@launch
            convMeta.delete()
            if (LlamaNative.saveState(convBin.path)) convMeta.writeText(sig)
        }
    }

    private fun saveConversation() {
        val arr = JSONArray()
        for (m in msgs) {
            arr.put(JSONObject().put("id", m.id).put("role", m.role).put("display", m.display)
                .put("sent", m.sent).put("stats", m.stats ?: ""))
        }
        val o = JSONObject().put("ctxStart", ctxStart).put("lastNoteMs", lastNoteMs ?: -1L)
            .put("nextId", nextId).put("msgs", arr)
        val snapshotText = o.toString()
        viewModelScope.launch(Dispatchers.IO) {
            val tmp = File(dir, "conversa.json.tmp")
            tmp.writeText(snapshotText)
            tmp.renameTo(convJson)
        }
    }

    private fun loadConversation() {
        try {
            val o = JSONObject(convJson.readTextOrNull() ?: return)
            val arr = o.getJSONArray("msgs")
            for (i in 0 until arr.length()) {
                val m = arr.getJSONObject(i)
                msgs.add(Msg(m.getLong("id"), m.getString("role"), m.getString("display"),
                    m.getString("sent"), m.optString("stats").ifEmpty { null }))
            }
            ctxStart = o.optInt("ctxStart", 0).coerceIn(0, msgs.size)
            lastNoteMs = o.optLong("lastNoteMs", -1L).takeIf { it > 0 }
            nextId = maxOf(o.optLong("nextId", 1L), (msgs.maxOfOrNull { it.id } ?: 0L) + 1)
        } catch (_: Exception) {
            msgs.clear()
        }
    }

    // =====================================================================
    // Integração com o celular
    // =====================================================================

    fun prefill(text: String) {
        input = text
        screen = Screen.CHAT
        focusRequests++
    }

    fun requestVoice() { screen = Screen.CHAT; voiceRequests++ }

    fun speak(text: String) {
        val t = tts
        if (t == null || !ttsReady) { toast("Leitura em voz alta indisponível neste aparelho."); return }
        t.speak(text.replace(Regex("[*#`_]"), ""), TextToSpeech.QUEUE_FLUSH, null, "meddie")
    }

    fun summarizeNotifications(list: List<Notif>) {
        if (list.isEmpty()) return
        val fmt = SimpleDateFormat("HH:mm", Locale.forLanguageTag("pt-BR"))
        val body = list.take(25).joinToString("\n\n") {
            "- ${it.app} · ${it.title} (${fmt.format(Date(it.time))}):\n${it.text.take(600)}"
        }
        screen = Screen.CHAT
        send("Resuma estas notificações em poucas linhas, agrupando por app e dizendo o que parece pedir resposta minha:\n\n$body")
    }

    fun draftReply(n: Notif) {
        screen = Screen.CHAT
        send("Rascunhe uma resposta curta para esta mensagem de ${n.title} no ${n.app}. " +
            "Escreva só o texto da resposta.\n\n\"${n.text.take(1500)}\"", replyKey = n.key)
    }

    fun openReplyDialog(m: Msg) {
        val n = NotifStore.find(m.replyKey)
        if (n == null || !n.canReply) {
            toast("A notificação já não está disponível. Copie o texto e responda pelo app.")
            return
        }
        replyDraft = n to m.display.trim().removeSurrounding("\"")
    }

    /** Envio real: só acontece pelo botão "Enviar" do diálogo, com o texto revisado. */
    fun confirmReply(text: String) {
        val (n, _) = replyDraft ?: return
        replyDraft = null
        val ok = NotifStore.sendReply(ctx, n, text.trim())
        toast(if (ok) "Resposta enviada para ${n.title}." else "Não consegui enviar. Responda pelo ${n.app}.")
        if (ok) NotifStore.remove(n.key)
    }

    // =====================================================================
    // Ajustes e modelo
    // =====================================================================

    fun applySettings(newThreads: Int, newBatch: Int, newCtx: Int, newShowStats: Boolean) {
        val ctxChanged = newCtx != nCtx
        threads = newThreads; threadsBatch = newBatch; nCtx = newCtx; showStats = newShowStats
        prefs.edit().putInt("threads", newThreads).putInt("threadsBatch", newBatch)
            .putInt("nCtx", newCtx).putBoolean("showStats", newShowStats).apply()
        if (ctxChanged && modelFile.exists()) {
            reloadModel()
        } else {
            viewModelScope.launch(native) { if (loaded) LlamaNative.setThreads(newThreads, newBatch) }
        }
    }

    fun reloadModel() {
        if (generating) return
        viewModelScope.launch(native) {
            if (loaded) { LlamaNative.unload(); loaded = false; cachedText = null }
            withContext(Dispatchers.Main) { startModel() }
        }
    }

    fun rebuildPersona() {
        personaBin.delete(); personaMeta.delete(); convBin.delete(); convMeta.delete()
        reloadModel()
    }

    fun importModel(uri: Uri) {
        if (generating) return
        status = Status.COPIANDO
        copyProgress = 0f
        statusDetail = "Copiando o modelo para o armazenamento do app…"
        viewModelScope.launch(Dispatchers.IO) {
            val tmp = File(dir, "modelo.tmp")
            try {
                val cr = ctx.contentResolver
                val size = cr.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use {
                    if (it.moveToFirst()) it.getLong(0) else -1L
                } ?: -1L
                if (size > 0 && StatFs(dir.path).availableBytes < size + 300L * 1024 * 1024)
                    error("Falta espaço: o modelo tem ${size / 1_048_576} MB.")
                (cr.openInputStream(uri) ?: error("Não consegui abrir o arquivo.")).use { ins ->
                    FileOutputStream(tmp).use { out ->
                        val buf = ByteArray(8 shl 20)
                        var total = 0L
                        while (true) {
                            val n = ins.read(buf)
                            if (n < 0) break
                            if (total == 0L && (n < 4 || String(buf, 0, 4, Charsets.US_ASCII) != "GGUF"))
                                error("Esse arquivo não é um modelo .gguf.")
                            out.write(buf, 0, n)
                            total += n
                            if (size > 0) {
                                val p = total.toFloat() / size
                                withContext(Dispatchers.Main) { copyProgress = p }
                            }
                        }
                    }
                }
                withContext(native) {
                    if (loaded) { LlamaNative.unload(); loaded = false; cachedText = null }
                }
                modelFile.delete()
                if (!tmp.renameTo(modelFile)) error("Falha ao gravar o modelo.")
                listOf(personaBin, personaMeta, convBin, convMeta).forEach { it.delete() }
                withContext(Dispatchers.Main) { startModel() }
            } catch (e: Throwable) {
                tmp.delete()
                withContext(Dispatchers.Main) {
                    status = if (modelFile.exists()) Status.ERRO else Status.SEM_MODELO
                    statusDetail = e.message ?: e.toString()
                }
            }
        }
    }

    fun modelSizeMb() = if (modelFile.exists()) modelFile.length() / 1_048_576 else 0

    private fun toast(s: String) = Toast.makeText(ctx, s, Toast.LENGTH_LONG).show()

    override fun onCleared() {
        tts?.shutdown()
        native.executor.execute { if (loaded) LlamaNative.unload() }
        native.close()
        super.onCleared()
    }
}

private fun File.readTextOrNull(): String? = try { if (exists()) readText() else null } catch (_: Exception) { null }
