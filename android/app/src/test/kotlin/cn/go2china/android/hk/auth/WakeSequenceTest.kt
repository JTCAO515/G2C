package cn.go2china.android.hk.auth

import cn.go2china.android.hk.core.*
import java.io.IOException
import org.junit.Assert.*
import org.junit.Test

class WakeSequenceTest {
    private var active = true
    private val wake = WakeSequence { active }
    private val owner = object : HkClient {
        override val scope = "local"
        override fun isCurrent() = active
        override fun execute(request: HkRequest): HkResponse = error("No network during recovery")
    }

    @Test fun dotsMustBeDistinctAndResumeRejectsDelayedCompletion() {
        wake.advance(wake.turn)
        wake.dot(wake.turn, Eye.RIGHT)
        wake.dot(wake.turn, Eye.RIGHT)
        assertEquals(setOf(Eye.RIGHT), wake.turn.eyes)
        val one = wake.turn
        wake.pause()
        wake.dot(one, Eye.LEFT)
        wake.resume()
        assertEquals(setOf(Eye.RIGHT), wake.turn.eyes)
        wake.dot(one, Eye.LEFT)
        assertEquals(WakeStep.DOT, wake.turn.step)
        wake.dot(wake.turn, Eye.LEFT)
        val blinking = wake.turn
        wake.pause()
        wake.resume()
        wake.advance(blinking)
        assertEquals(WakeStep.BLINK, wake.turn.step)
        wake.advance(wake.turn)
        assertEquals(WakeStep.GREET, wake.turn.step)
        wake.advance(wake.turn)
        assertEquals(WakeStep.DONE, wake.turn.step)
        val finished = wake.turn
        wake.pause()
        wake.resume()
        assertSame(finished, wake.turn)
    }

    @Test fun accessibilityAndReducedMotionShareTheSameCurrentOwnerCheck() {
        wake.advance(wake.turn)
        wake.dot(wake.turn, null)
        assertEquals(WakeStep.BLINK, wake.turn.step)
        val reduced = WakeSequence { active }
        reduced.advance(reduced.turn, reduced = true)
        assertEquals(WakeStep.GREET, reduced.turn.step)
        active = false
        reduced.advance(reduced.turn)
        wake.advance(wake.turn)
        assertEquals(WakeStep.GREET, reduced.turn.step)
        assertEquals(WakeStep.BLINK, wake.turn.step)
    }

    @Test fun gestureOrTimerAloneCannotFinishTheDottingStage() {
        wake.skip(wake.turn)
        assertEquals(WakeStep.ARRIVING, wake.turn.step)
        wake.advance(wake.turn)
        wake.advance(wake.turn)
        assertEquals(WakeStep.DOT, wake.turn.step)
        wake.skip(wake.turn)
        assertEquals(WakeStep.DONE, wake.turn.step)
    }

    @Test fun readOnlyRecoveryDistinguishesEmptyUnreadableAndExpired() {
        assertNull((readSessionBook(owner) { null } as SavedBook.Loaded).copy)
        assertSame(SavedBook.Unreadable, readSessionBook(owner) { throw IOException() })
        assertSame(SavedBook.Unreadable, readSessionBook(owner) { throw java.security.GeneralSecurityException() })
        assertSame(SavedBook.Expired, readSessionBook(owner) { active = false; null })
        assertSame(SavedBook.Expired, readSessionBook(owner) { error("No access after expiry") })
    }

    @Test fun authorizationErrorsHaveSafeBilingualCopy() {
        for (failure in listOf(AuthResult.OFF, AuthResult.UNAVAILABLE, AuthResult.DENIED,
            AuthResult.INVITE_DENIED, AuthResult.CLOSED, AuthResult.EXPIRED, AuthResult.UNKNOWN)) {
            val en = checkNotNull(authNotice(failure, "en"))
            val zh = checkNotNull(authNotice(failure, "zh"))
            assertNotEquals(en, zh)
            assertFalse(zh.contains("已登录"))
        }
        assertNull(authNotice(AuthResult.SIGNED_IN, "en"))
    }

    @Test fun flightStepRunsOnlyWhenEnabledAndNotReducedMotion() {
        val flight = WakeSequence { active }
        flight.advance(flight.turn, reduced = false, withFlight = true)
        flight.dot(flight.turn, null)
        flight.advance(flight.turn, reduced = false, withFlight = true)
        assertEquals(WakeStep.GREET, flight.turn.step)
        flight.advance(flight.turn, reduced = false, withFlight = true)
        assertEquals(WakeStep.FLIGHT, flight.turn.step)
        flight.advance(flight.turn, reduced = false, withFlight = true)
        assertEquals(WakeStep.DONE, flight.turn.step)

        val reduced = WakeSequence { active }
        reduced.advance(reduced.turn, reduced = true, withFlight = true)
        assertEquals(WakeStep.GREET, reduced.turn.step)
        reduced.advance(reduced.turn, reduced = true, withFlight = true)
        assertEquals(WakeStep.DONE, reduced.turn.step)
    }

    @Test fun avatarFlightGeometryEasesSmoothlyAndReducedMotionFadesAtTarget() {
        val geometry = AvatarFlightGeometry(
            startCenterX = 200f, startCenterY = 400f, startSizePx = 104f,
            targetCenterX = 200f, targetCenterY = 40f, targetSizePx = 40f,
        )
        val start = geometry.sample(0f, reducedMotion = false)
        assertEquals(400f, start.centerY, 0.001f)
        assertEquals(104f, start.sizePx, 0.001f)
        val mid = geometry.sample(0.5f, reducedMotion = false)
        // easeOutCubic(0.5) = 0.875
        assertEquals(400f + (40f - 400f) * 0.875f, mid.centerY, 0.01f)
        assertEquals(104f + (40f - 104f) * 0.875f, mid.sizePx, 0.01f)
        val end = geometry.sample(1f, reducedMotion = false)
        assertEquals(40f, end.centerY, 0.001f)
        assertEquals(40f, end.sizePx, 0.001f)

        val reducedMid = geometry.sample(0.4f, reducedMotion = true)
        assertEquals(40f, reducedMid.centerY, 0.001f)
        assertEquals(40f, reducedMid.sizePx, 0.001f)
        assertEquals(0.4f, reducedMid.alpha, 0.001f)
    }

    @Test fun interruptionAndSessionExpiryDuringFlightAbortWithoutCompletionCallback() {
        var completions = 0
        val seq = WakeSequence(current = { active }, onCompleted = { completions++ })
        seq.advance(seq.turn, withFlight = true)
        seq.dot(seq.turn, null)
        seq.advance(seq.turn, withFlight = true)
        seq.advance(seq.turn, withFlight = true)
        assertEquals(WakeStep.FLIGHT, seq.turn.step)
        val flightTurn = seq.turn
        seq.pause()
        seq.advance(flightTurn, withFlight = true)
        assertEquals(WakeStep.FLIGHT, seq.turn.step)
        assertEquals(0, completions)
        active = false
        assertTrue(seq.abortIfInactive())
        seq.resume()
        seq.advance(seq.turn, withFlight = true)
        assertTrue(seq.turn.paused)
        assertEquals(0, completions)
    }

    @Test fun skipAndFullCompletionInvokeCallbackOnlyWhileCurrent() {
        var completions = 0
        val seq = WakeSequence(current = { active }, onCompleted = { completions++ })
        seq.advance(seq.turn)
        seq.skip(seq.turn)
        assertEquals(WakeStep.DONE, seq.turn.step)
        assertEquals(1, completions)
    }
}
