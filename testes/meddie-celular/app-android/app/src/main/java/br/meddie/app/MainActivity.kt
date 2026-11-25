package br.meddie.app

import android.content.ActivityNotFoundException
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.speech.RecognizerIntent
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt

class MainActivity : ComponentActivity() {

    companion object {
        const val EXTRA_FROM_SHORTCUT = "br.meddie.app.FROM_SHORTCUT"
    }

    private val vm: MeddieViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) handleIntent(intent)
        setContent { MeddieTheme { MeddieApp(vm) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(i: Intent?) {
        when (i?.action) {
            Intent.ACTION_SEND -> {
                val t = i.getStringExtra(Intent.EXTRA_TEXT)?.trim()
                if (!t.isNullOrEmpty()) vm.prefill("Sobre este texto:\n\n\"${t.take(6000)}\"\n\n")
            }
            Intent.ACTION_ASSIST -> vm.requestVoice()
            else -> if (i?.getBooleanExtra(EXTRA_FROM_SHORTCUT, false) == true) vm.requestVoice()
        }
    }

    override fun onStop() {
        super.onStop()
        vm.saveSnapshot()
    }
}

private val Ambar = Color(0xFFF0B04A)

@Composable
fun MeddieTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Ambar,
            onPrimary = Color(0xFF1B1408),
            primaryContainer = Color(0xFF3A2E17),
            onPrimaryContainer = Color(0xFFF7E6C4),
            background = Color(0xFF15171C),
            surface = Color(0xFF15171C),
            surfaceVariant = Color(0xFF232733),
            onSurfaceVariant = Color(0xFFC9CCD6),
        ),
        content = content,
    )
}

@Composable
fun MeddieApp(vm: MeddieViewModel) {
    when {
        vm.status == MeddieViewModel.Status.SEM_MODELO || vm.status == MeddieViewModel.Status.COPIANDO ->
            SetupScreen(vm)
        vm.screen == MeddieViewModel.Screen.NOTIFS -> NotifsScreen(vm)
        vm.screen == MeddieViewModel.Screen.AJUSTES -> SettingsScreen(vm)
        else -> ChatScreen(vm)
    }
    vm.replyDraft?.let { (n, draft) -> ReplyDialog(vm, n, draft) }
}

// ---------------------------------------------------------------------------
// Primeira abertura: escolher o arquivo do modelo
// ---------------------------------------------------------------------------

@Composable
fun SetupScreen(vm: MeddieViewModel) {
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) vm.importModel(uri)
    }
    Scaffold { pad ->
        Column(
            Modifier.fillMaxSize().padding(pad).padding(24.dp),
            verticalArrangement = Arrangement.Center,
        ) {
            Text("Meddie", fontSize = 34.sp, fontWeight = FontWeight.Bold, color = Ambar)
            Spacer(Modifier.height(12.dp))
            Text("Tudo roda no celular, sem internet. Para começar, escolha o arquivo do modelo " +
                "(.gguf) que você copiou do PC, por exemplo qwen3.5-4b-q4_k_m.gguf na pasta Download.")
            Spacer(Modifier.height(8.dp))
            Text("O arquivo é copiado uma vez para dentro do app (2,5 GB). Depois, pode apagar o da pasta Download.",
                style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(24.dp))
            if (vm.status == MeddieViewModel.Status.COPIANDO) {
                LinearProgressIndicator(progress = { vm.copyProgress }, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(8.dp))
                Text("${(vm.copyProgress * 100).roundToInt()}%")
            } else {
                Button(onClick = { picker.launch(arrayOf("*/*")) }) { Text("Escolher o modelo") }
            }
            if (vm.statusDetail.isNotBlank() && vm.status != MeddieViewModel.Status.COPIANDO) {
                Spacer(Modifier.height(16.dp))
                Text(vm.statusDetail, color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Conversa
// ---------------------------------------------------------------------------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(vm: MeddieViewModel) {
    val context = LocalContext.current
    val listState = rememberLazyListState()
    val focus = remember { FocusRequester() }

    val voice = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { res ->
        val said = res.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
        if (!said.isNullOrBlank()) vm.input = (vm.input.trimEnd() + " " + said).trim()
    }
    fun startVoice() {
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR")
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            .putExtra(RecognizerIntent.EXTRA_PROMPT, "Fale com a Meddie")
        try { voice.launch(i) } catch (_: ActivityNotFoundException) {
            Toast.makeText(context, "Reconhecimento de voz indisponível.", Toast.LENGTH_LONG).show()
        }
    }

    LaunchedEffect(vm.voiceRequests) { if (vm.voiceRequests > 0) startVoice() }
    LaunchedEffect(vm.focusRequests) { if (vm.focusRequests > 0) runCatching { focus.requestFocus() } }
    val lastLen = vm.msgs.lastOrNull()?.display?.length ?: 0
    LaunchedEffect(vm.msgs.size, lastLen) {
        if (vm.msgs.isNotEmpty()) listState.scrollToItem(vm.msgs.size - 1, Int.MAX_VALUE / 2)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("Meddie", fontWeight = FontWeight.Bold)
                        Text(vm.status.label, style = MaterialTheme.typography.labelSmall,
                            color = if (vm.status == MeddieViewModel.Status.ERRO) MaterialTheme.colorScheme.error
                            else MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                actions = {
                    IconButton(onClick = { vm.screen = MeddieViewModel.Screen.NOTIFS }) {
                        Icon(Icons.Filled.Notifications, "Notificações")
                    }
                    IconButton(onClick = { vm.newConversation() }, enabled = !vm.generating) {
                        Icon(Icons.Filled.Add, "Nova conversa")
                    }
                    IconButton(onClick = { vm.screen = MeddieViewModel.Screen.AJUSTES }) {
                        Icon(Icons.Filled.Settings, "Ajustes")
                    }
                },
            )
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).consumeWindowInsets(pad).imePadding()) {
            if (vm.status != MeddieViewModel.Status.PRONTA && vm.statusDetail.isNotBlank() &&
                vm.status != MeddieViewModel.Status.LENDO && vm.status != MeddieViewModel.Status.RESPONDENDO) {
                Text(vm.statusDetail, style = MaterialTheme.typography.bodySmall,
                    color = if (vm.status == MeddieViewModel.Status.ERRO) MaterialTheme.colorScheme.error
                    else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
            }
            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth(),
                contentPadding = PaddingValues(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (vm.msgs.isEmpty()) {
                    item {
                        Text(
                            if (vm.status == MeddieViewModel.Status.PRONTA) "Pronta. ${vm.statusDetail}"
                            else "Pode digitar: a mensagem espera o modelo ficar pronto.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                items(vm.msgs, key = { it.id }) { m -> MessageBubble(vm, m) }
            }
            Row(
                Modifier.fillMaxWidth().padding(8.dp),
                verticalAlignment = Alignment.Bottom,
            ) {
                OutlinedTextField(
                    value = vm.input,
                    onValueChange = { vm.input = it },
                    modifier = Modifier.weight(1f).focusRequester(focus),
                    placeholder = { Text("Mensagem") },
                    maxLines = 6,
                )
                IconButton(onClick = { startVoice() }) {
                    Icon(painterResource(R.drawable.ic_mic), "Falar")
                }
                if (vm.generating) {
                    IconButton(onClick = { vm.stop() }) { Icon(Icons.Filled.Close, "Parar") }
                } else {
                    IconButton(onClick = { vm.send() }, enabled = vm.input.isNotBlank()) {
                        Icon(Icons.AutoMirrored.Filled.Send, "Enviar")
                    }
                }
            }
        }
    }
}

@Composable
fun MessageBubble(vm: MeddieViewModel, m: Msg) {
    when (m.role) {
        Msg.INFO -> Text(m.display, style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp))
        Msg.USER -> Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
            Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(14.dp),
                modifier = Modifier.widthIn(max = 320.dp)) {
                SelectionContainer {
                    Text(m.display, modifier = Modifier.padding(10.dp),
                        maxLines = 30, overflow = TextOverflow.Ellipsis)
                }
            }
        }
        else -> Column(Modifier.fillMaxWidth()) {
            Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(14.dp),
                modifier = Modifier.widthIn(max = 340.dp)) {
                SelectionContainer {
                    Text(m.display.ifEmpty { "…" }, modifier = Modifier.padding(10.dp))
                }
            }
            if (m.stats != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { vm.speak(m.display) }) { Text("Ouvir") }
                    if (m.replyKey != null) {
                        TextButton(onClick = { vm.openReplyDialog(m) }) { Text("Usar como resposta") }
                    }
                }
                if (vm.showStats) {
                    Text(m.stats, style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(start = 4.dp))
                }
            }
        }
    }
}

@Composable
fun ReplyDialog(vm: MeddieViewModel, n: Notif, draft: String) {
    var text by remember(n.key, draft) { mutableStateOf(draft) }
    AlertDialog(
        onDismissRequest = { vm.replyDraft = null },
        title = { Text("Responder ${n.title} (${n.app})") },
        text = {
            Column {
                Text("Revise o texto. Ele só será enviado se você tocar em Enviar.",
                    style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(value = text, onValueChange = { text = it }, minLines = 3)
            }
        },
        confirmButton = {
            Button(onClick = { vm.confirmReply(text) }, enabled = text.isNotBlank()) { Text("Enviar") }
        },
        dismissButton = { TextButton(onClick = { vm.replyDraft = null }) { Text("Cancelar") } },
    )
}

// ---------------------------------------------------------------------------
// Notificações
// ---------------------------------------------------------------------------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NotifsScreen(vm: MeddieViewModel) {
    val context = LocalContext.current
    var granted by remember { mutableStateOf(NotifStore.hasAccess(context)) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { granted = NotifStore.hasAccess(context) }
    val items by NotifStore.items.collectAsState()
    val fmt = remember { SimpleDateFormat("HH:mm", Locale.forLanguageTag("pt-BR")) }
    BackHandler { vm.screen = MeddieViewModel.Screen.CHAT }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("Notificações") },
            navigationIcon = {
                IconButton(onClick = { vm.screen = MeddieViewModel.Screen.CHAT }) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, "Voltar")
                }
            },
        )
    }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            if (!granted) {
                Card(Modifier.padding(16.dp)) {
                    Column(Modifier.padding(16.dp)) {
                        Text("A Meddie ainda não pode ler notificações.", fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(8.dp))
                        Text("1. Toque no botão e ative a Meddie na lista.\n" +
                            "2. Se o Android disser \"configuração restrita\": abra Configurações > Apps > Meddie, " +
                            "toque nos três pontos (canto de cima) > Permitir configurações restritas, e volte ao passo 1.")
                        Spacer(Modifier.height(12.dp))
                        Button(onClick = {
                            context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                        }) { Text("Dar acesso às notificações") }
                        Spacer(Modifier.height(8.dp))
                        Text("O que a Meddie lê fica só na memória do app, no celular. Nada é enviado sem você tocar em Enviar.",
                            style = MaterialTheme.typography.bodySmall)
                    }
                }
            } else {
                Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.summarizeNotifications(items) },
                        enabled = items.isNotEmpty() && !vm.generating) { Text("Resumir todas") }
                    OutlinedButton(onClick = { NotifStore.clear() }, enabled = items.isNotEmpty()) { Text("Limpar") }
                }
                if (items.isEmpty()) {
                    Text("Nenhuma notificação desde que a Meddie foi aberta.",
                        modifier = Modifier.padding(16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(items, key = { it.key }) { n ->
                        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                            Column(Modifier.padding(12.dp).fillMaxWidth()) {
                                Text("${n.app} · ${fmt.format(Date(n.time))}", style = MaterialTheme.typography.labelSmall,
                                    color = Ambar)
                                Text(n.title, fontWeight = FontWeight.Bold)
                                Text(n.text, maxLines = 5, overflow = TextOverflow.Ellipsis)
                                if (n.canReply) {
                                    TextButton(onClick = { vm.draftReply(n) }, enabled = !vm.generating) {
                                        Text("Rascunhar resposta")
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Ajustes
// ---------------------------------------------------------------------------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(vm: MeddieViewModel) {
    var t by remember { mutableFloatStateOf(vm.threads.toFloat()) }
    var tb by remember { mutableFloatStateOf(vm.threadsBatch.toFloat()) }
    var ctx by remember { mutableIntStateOf(vm.nCtx) }
    var stats by remember { mutableStateOf(vm.showStats) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) { vm.importModel(uri); vm.screen = MeddieViewModel.Screen.CHAT }
    }
    BackHandler { vm.screen = MeddieViewModel.Screen.CHAT }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("Ajustes") },
            navigationIcon = {
                IconButton(onClick = { vm.screen = MeddieViewModel.Screen.CHAT }) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, "Voltar")
                }
            },
        )
    }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).padding(16.dp).verticalScroll(rememberScrollState())) {
            Text("Threads na escrita: ${t.roundToInt()}")
            Slider(value = t, onValueChange = { t = it }, valueRange = 1f..8f, steps = 6)
            Text("Threads na leitura do prompt: ${tb.roundToInt()}")
            Slider(value = tb, onValueChange = { tb = it }, valueRange = 1f..8f, steps = 6)
            Text("O S23 tem 1 núcleo muito rápido, 4 rápidos e 3 econômicos. Compare a velocidade abaixo de cada resposta.",
                style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(16.dp))
            Text("Janela de contexto (recarrega o modelo)")
            listOf(4096, 8192, 12288).forEach { v ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = ctx == v, onClick = { ctx = v })
                    Text("$v tokens")
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Switch(checked = stats, onCheckedChange = { stats = it })
                Spacer(Modifier.padding(4.dp))
                Text("Mostrar tempos abaixo das respostas")
            }
            Spacer(Modifier.height(8.dp))
            Button(onClick = {
                vm.applySettings(t.roundToInt(), tb.roundToInt(), ctx, stats)
                vm.screen = MeddieViewModel.Screen.CHAT
            }, enabled = !vm.generating) { Text("Aplicar") }

            HorizontalDivider(Modifier.padding(vertical = 16.dp))
            Text("Modelo: ${vm.modelSizeMb()} MB · ${vm.status.label}")
            Text(vm.statusDetail, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(8.dp))
            OutlinedButton(onClick = { picker.launch(arrayOf("*/*")) }, enabled = !vm.generating) {
                Text("Trocar o modelo (.gguf)")
            }
            OutlinedButton(onClick = { vm.rebuildPersona(); vm.screen = MeddieViewModel.Screen.CHAT },
                enabled = !vm.generating) { Text("Refazer persona e recarregar") }

            HorizontalDivider(Modifier.padding(vertical = 16.dp))
            Text("Atalhos", fontWeight = FontWeight.Bold)
            Text("• Configurações rápidas: edite os botões e arraste \"Meddie\" para abrir já ouvindo.\n" +
                "• Compartilhar: em qualquer app, Compartilhar > Meddie.\n" +
                "• Assistente: Configurações > Apps > Escolher apps padrão > App de assistente digital " +
                "(a Meddie pode não aparecer nesta versão).",
                style = MaterialTheme.typography.bodySmall)

            if (vm.systemInfo.isNotBlank()) {
                HorizontalDivider(Modifier.padding(vertical = 16.dp))
                Text("Sistema", fontWeight = FontWeight.Bold)
                Text(vm.systemInfo, style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}
