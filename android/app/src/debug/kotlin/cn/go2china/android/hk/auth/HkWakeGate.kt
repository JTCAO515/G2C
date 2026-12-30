package cn.go2china.android.hk.auth

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Only the existing authenticated root may hand a verified owner to this gate.
 * Persisted wake-receipt reads run off the main thread via `produceState` (never synchronous
 * `SharedPreferences` disk I/O during composition).
 */
@Composable
internal fun HkWakeGate(
    session: HkSession,
    language: String,
    header: @Composable () -> Unit,
    flightTarget: AvatarFlightTarget = AvatarFlightTarget(),
    onExpired: (() -> Unit)? = null,
    content: @Composable () -> Unit,
) {
    val client = session.client
    if (client == null || !client.isCurrent()) {
        content()
        return
    }
    var localCompleted by remember(session, client) { mutableStateOf(false) }
    val wakeState by produceState<Pair<Boolean, WakeSequence?>?>(null, session, client) {
        value = withContext(Dispatchers.IO) {
            val done = session.isWakeCompleted(client)
            if (done) true to null else false to session.wakeFor(client)
        }
    }
    if (localCompleted) {
        content()
        return
    }
    val resolved = wakeState
    if (resolved == null) {
        Box(Modifier.fillMaxSize())
        return
    }
    if (resolved.first) {
        content()
        return
    }
    val sequence = resolved.second
    if (sequence == null) {
        LaunchedEffect(client) { if (!client.isCurrent()) onExpired?.invoke() }
        content()
        return
    }
    if (sequence.turn.step == WakeStep.DONE) {
        LaunchedEffect(client, sequence) {
            if (client.isCurrent()) {
                withContext(Dispatchers.IO) { session.completeWake(client) }
                localCompleted = true
            } else {
                onExpired?.invoke()
            }
        }
        content()
    } else key(client) {
        Column(Modifier.fillMaxSize()) {
            header()
            Box(Modifier.weight(1f)) {
                WakeCeremony(
                    sequence = sequence,
                    language = language,
                    enableFlight = true,
                    flightTarget = flightTarget,
                    onExpired = onExpired,
                )
            }
        }
    }
}
