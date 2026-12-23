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
}
