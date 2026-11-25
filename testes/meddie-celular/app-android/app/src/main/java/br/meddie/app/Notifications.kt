package br.meddie.app

import android.app.Notification
import android.app.PendingIntent
import android.app.RemoteInput
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

/** Uma notificação lida. Fica SÓ na memória do app (some quando o app é fechado pelo sistema). */
data class Notif(
    val key: String,
    val pkg: String,
    val app: String,
    val title: String,
    val text: String,
    val time: Long,
    val replyAction: Notification.Action?,
) {
    val canReply get() = replyAction != null
}

object NotifStore {
    private const val MAX = 60
    private val _items = MutableStateFlow<List<Notif>>(emptyList())
    val items: StateFlow<List<Notif>> = _items.asStateFlow()

    fun upsert(n: Notif) = _items.update { list ->
        (listOf(n) + list.filter { it.key != n.key }).sortedByDescending { it.time }.take(MAX)
    }

    fun remove(key: String) = _items.update { list -> list.filter { it.key != key } }
    fun clear() = _items.update { emptyList() }
    fun find(key: String?) = key?.let { k -> _items.value.firstOrNull { it.key == k } }

    fun hasAccess(ctx: Context) =
        NotificationManagerCompat.getEnabledListenerPackages(ctx).contains(ctx.packageName)

    /**
     * Envia a resposta pela ação "Responder" da própria notificação.
     * Só é chamado pelo botão "Enviar" depois que o usuário revisou o texto.
     */
    fun sendReply(ctx: Context, n: Notif, text: String): Boolean {
        val action = n.replyAction ?: return false
        val inputs = action.remoteInputs ?: return false
        val intent = Intent()
        val results = Bundle()
        for (ri in inputs) results.putCharSequence(ri.resultKey, text)
        RemoteInput.addResultsToIntent(inputs, intent, results)
        return try {
            action.actionIntent.send(ctx, 0, intent)
            true
        } catch (e: PendingIntent.CanceledException) {
            false
        }
    }
}

class MeddieNotificationListener : NotificationListenerService() {

    override fun onListenerConnected() {
        try {
            activeNotifications?.forEach { sbn -> parse(sbn)?.let(NotifStore::upsert) }
        } catch (_: SecurityException) { }
    }

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        parse(sbn)?.let(NotifStore::upsert)
    }

    private fun appLabel(pkg: String): String = when (pkg) {
        "com.whatsapp" -> "WhatsApp"
        "com.whatsapp.w4b" -> "WhatsApp Business"
        else -> try {
            packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
        } catch (_: Exception) { pkg }
    }

    private fun parse(sbn: StatusBarNotification): Notif? {
        if (sbn.packageName == packageName) return null
        val n = sbn.notification ?: return null
        if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return null
        if (sbn.isOngoing) return null
        val ex = n.extras ?: return null

        var title = ex.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        var text = ""
        // Conversas (WhatsApp, Telegram, SMS...) trazem as últimas mensagens com o remetente
        val style = NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(n)
        if (style != null && style.messages.isNotEmpty()) {
            style.conversationTitle?.toString()?.takeIf { it.isNotBlank() }?.let { title = it }
            text = style.messages.takeLast(6).joinToString("\n") { m ->
                val who = m.person?.name?.toString()
                if (who.isNullOrBlank() || who == title) m.text.toString() else "$who: ${m.text}"
            }
        }
        if (text.isBlank()) {
            text = (ex.getCharSequence(Notification.EXTRA_BIG_TEXT)
                ?: ex.getCharSequence(Notification.EXTRA_TEXT))?.toString().orEmpty()
        }
        if (title.isBlank() && text.isBlank()) return null

        val reply = n.actions?.firstOrNull { a ->
            a.remoteInputs?.any { it.allowFreeFormInput } == true
        }
        return Notif(sbn.key, sbn.packageName, appLabel(sbn.packageName), title, text.trim(),
            sbn.postTime, reply)
    }
}
