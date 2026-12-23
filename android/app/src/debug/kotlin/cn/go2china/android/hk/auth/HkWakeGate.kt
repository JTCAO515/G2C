package cn.go2china.android.hk.auth

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.key
import androidx.compose.ui.Modifier
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Only the existing authenticated root may hand a verified owner to this gate. */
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
    if (session.isWakeCompleted(client)) {
        content()
        return
    }
    val sequence = session.wakeFor(client)
    if (sequence == null) {
        LaunchedEffect(client) { onExpired?.invoke() }
        content()
        return
    }
    if (sequence.turn.step == WakeStep.DONE) {
        LaunchedEffect(client, sequence) {
            if (client.isCurrent()) {
                withContext(Dispatchers.IO) { session.completeWake(client) }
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
