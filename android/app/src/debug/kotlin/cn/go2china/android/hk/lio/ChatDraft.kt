package cn.go2china.android.hk.lio

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import cn.go2china.android.hk.core.HkClient
import java.io.IOException
import java.security.KeyStore
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import kotlinx.coroutines.*

private fun draftKey(alias: String, create: Boolean): SecretKey {
    val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    if (keys.containsAlias(alias)) {
        return keys.getKey(alias, null) as? SecretKey ?: throw IOException("Draft key unavailable")
    }
    if (!create) throw IOException("Draft key missing")
    val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
        .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build()
    return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
        init(spec)
        generateKey()
    }
}

internal class ChatDraft(private val store: LocalDraft, private val scope: CoroutineScope) {
    var text by mutableStateOf("")
        private set
    var ready by mutableStateOf(false)
        private set
    var failed by mutableStateOf(false)
        private set
    private var scheduled: Job? = null

    suspend fun restore() {
        try {
            text = withContext(Dispatchers.IO) { store.restore() }
            ready = true
            failed = false
        } catch (_: IOException) {
            failed = true
        }
    }

    fun change(value: String) {
        if (value == text) return
        text = value
        val revision = store.edit(value)
        scheduled?.cancel()
        scheduled = scope.launch {
            delay(DRAFT_DELAY_MS)
            try {
                withContext(Dispatchers.IO) { store.flush(revision) }
                failed = false
            } catch (_: IOException) {
                failed = true
            }
        }
    }

    fun flush(): Boolean {
        if (!ready) return false
        scheduled?.cancel()
        return try {
            store.flush()
            failed = false
            true
        } catch (_: IOException) {
            failed = true
            false
        }
    }

    // A refusal can arrive after the traveler has already started the next draft.
    fun returnRejected(value: String): Boolean {
        if (text.isNotEmpty()) return false
        change(value)
        flush()
        return true
    }

    // Remove the unsent copy before posting. A tab change or a lost ACK cannot resurrect it.
    fun takeForSend(): Boolean {
        val outgoing = text
        change("")
        if (flush()) return true
        change(outgoing)
        return false
    }
}

@Composable
internal fun rememberChatDraft(client: HkClient, conversationId: String? = null): ChatDraft {
    val dir = LocalContext.current.noBackupFilesDir
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val jobs = rememberCoroutineScope()
    val draft = remember(client, conversationId) {
        ChatDraft(LocalDraft.forConversation(client, dir, conversationId, ::draftKey), jobs)
    }
    LaunchedEffect(draft) { draft.restore() }
    DisposableEffect(lifecycle, draft) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE && client.isCurrent()) draft.flush()
        }
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
            if (client.isCurrent()) draft.flush()
        }
    }
    return draft
}
