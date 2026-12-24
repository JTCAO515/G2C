package cn.go2china.android.hk.auth

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

internal enum class WakeStep { ARRIVING, DOT, BLINK, GREET, FLIGHT, DONE }
internal enum class Eye { LEFT, RIGHT }

internal data class AvatarFlightGeometry(
    val startCenterX: Float,
    val startCenterY: Float,
    val startSizePx: Float,
    val targetCenterX: Float,
    val targetCenterY: Float,
    val targetSizePx: Float,
) {
    fun sample(progress: Float, reducedMotion: Boolean): AvatarFlightFrame {
        val clamped = progress.coerceIn(0f, 1f)
        if (reducedMotion) {
            return AvatarFlightFrame(
                centerX = targetCenterX,
                centerY = targetCenterY,
                sizePx = targetSizePx,
                alpha = clamped,
                revealProgress = clamped,
            )
        }
        val inverse = 1f - clamped
        val eased = 1f - inverse * inverse * inverse // easeOutCubic, matching iOS LioSignInHandoffTimeline
        return AvatarFlightFrame(
            centerX = startCenterX + (targetCenterX - startCenterX) * eased,
            centerY = startCenterY + (targetCenterY - startCenterY) * eased,
            sizePx = startSizePx + (targetSizePx - startSizePx) * eased,
            alpha = 1f,
            revealProgress = eased,
        )
    }
}

internal data class AvatarFlightFrame(
    val centerX: Float,
    val centerY: Float,
    val sizePx: Float,
    val alpha: Float,
    val revealProgress: Float,
)

// A new turn invalidates delayed callbacks even if an interruption resumes the same stage.
internal class WakeTurn(val step: WakeStep, val eyes: Set<Eye> = emptySet(), val paused: Boolean = false)

internal class WakeSequence(
    private val onCompleted: (() -> Unit)? = null,
    private val current: () -> Boolean,
) {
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

    fun advance(from: WakeTurn, reduced: Boolean = false, withFlight: Boolean = false) {
        if (!accepts(from)) return
        val step = when (from.step) {
            WakeStep.ARRIVING -> if (reduced) WakeStep.GREET else WakeStep.DOT
            WakeStep.BLINK -> WakeStep.GREET
            WakeStep.GREET -> if (withFlight && !reduced) WakeStep.FLIGHT else WakeStep.DONE
            WakeStep.FLIGHT -> WakeStep.DONE
            WakeStep.DOT, WakeStep.DONE -> return
        }
        turn = WakeTurn(step)
        if (step == WakeStep.DONE && current()) onCompleted?.invoke()
    }

    fun skip(from: WakeTurn) {
        if (!accepts(from) || from.step != WakeStep.DOT) return
        turn = WakeTurn(WakeStep.DONE)
        if (current()) onCompleted?.invoke()
    }

    /** Aborts any in-flight ceremony when the owning session expires or switches accounts. */
    fun abortIfInactive(): Boolean {
        if (current()) return false
        pause()
        return true
    }
}
