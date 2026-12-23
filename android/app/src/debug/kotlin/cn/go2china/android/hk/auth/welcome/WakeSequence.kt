package cn.go2china.android.hk.auth

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

internal enum class WakeStep { ARRIVING, DOT, BLINK, GREET, DONE }
internal enum class Eye { LEFT, RIGHT }

// A new turn invalidates delayed callbacks even if an interruption resumes the same stage.
internal class WakeTurn(val step: WakeStep, val eyes: Set<Eye> = emptySet(), val paused: Boolean = false)

internal class WakeSequence(private val current: () -> Boolean) {
    var turn by mutableStateOf(WakeTurn(WakeStep.ARRIVING))
        private set

    fun pause() {
        if (!turn.paused && turn.step != WakeStep.DONE) turn = WakeTurn(turn.step, turn.eyes, true)
    }

    fun resume() {
        if (turn.paused && current()) turn = WakeTurn(turn.step, turn.eyes)
    }

    private fun accepts(from: WakeTurn) = turn === from && !from.paused && current()

    fun dot(from: WakeTurn, eye: Eye?) {
        if (!accepts(from) || from.step != WakeStep.DOT || eye in from.eyes) return
        val selected = if (eye == null) Eye.entries.toSet() else from.eyes + eye
        turn = WakeTurn(if (selected.size == 2) WakeStep.BLINK else WakeStep.DOT, selected)
    }

    fun advance(from: WakeTurn, reduced: Boolean = false) {
        if (!accepts(from)) return
        val step = when (from.step) {
            WakeStep.ARRIVING -> if (reduced) WakeStep.GREET else WakeStep.DOT
            WakeStep.BLINK -> WakeStep.GREET
            WakeStep.GREET -> WakeStep.DONE
            WakeStep.DOT, WakeStep.DONE -> return
        }
        turn = WakeTurn(step)
    }

    fun skip(from: WakeTurn) {
        if (accepts(from) && from.step == WakeStep.DOT) turn = WakeTurn(WakeStep.DONE)
    }
}
