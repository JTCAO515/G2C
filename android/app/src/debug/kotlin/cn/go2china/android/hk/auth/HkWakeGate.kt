package cn.go2china.android.hk.auth

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Modifier

/** Only the existing authenticated root may hand a verified owner to this gate. */
@Composable
internal fun HkWakeGate(
    session: HkSession, language: String, header: @Composable () -> Unit, content: @Composable () -> Unit
) {
    val client = session.client
    if (client == null) {
        content()
        return
    }
    val sequence = session.wakeFor(client) ?: return
    if (sequence.turn.step == WakeStep.DONE) {
        content()
    } else key(client) {
        Column(Modifier.fillMaxSize()) {
            header()
            Box(Modifier.weight(1f)) { WakeCeremony(sequence, language) }
        }
    }
}
