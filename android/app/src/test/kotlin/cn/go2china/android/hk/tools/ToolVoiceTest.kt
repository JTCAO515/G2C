package cn.go2china.android.hk.tools

import kotlinx.coroutines.*
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException

class ToolVoiceTest {
    private class Synthetic(private val supply: (Int) -> Int) : VoiceSource {
        var starts = 0
        var closes = 0
        var reads = 0
        var chunk: ShortArray? = null
        override fun start() { starts++ }
        override fun read(samples: ShortArray, limit: Int): Int {
            chunk = samples
            reads++
            samples.fill(0x1234)
            return supply(limit)
        }
        override fun close() { closes++ }
    }

    private fun simulate(take: VoiceTake, input: Synthetic, permit: () -> Boolean = { true },
        clock: () -> Long = { 0L }): TakeResult = runBlocking {
        take.capture(permit, clock, { input }) { }
    }

    @Test fun noSourceBeforePermissionOrAfterEarlyRelease() = runBlocking {
        for (operation in listOf("denied", "cancelled", "released")) {
            val take = VoiceTake()
            if (operation == "cancelled") take.cancel()
            if (operation == "released") take.release()
            val result = take.capture({ operation != "denied" }, { 0L }, { error("opened input") }) { }
            assertSame(TakeResult.Dropped, result)
        }
    }

    @Test fun releaseWhileOpeningNeverStartsAndReleasesTheSource() = runBlocking {
        val take = VoiceTake()
        val input = Synthetic { error("Cannot read after release") }
        val result = take.capture({ true }, { 0L }, { take.release(); input }) { }
        assertSame(TakeResult.Dropped, result)
        assertFalse(take.held)
        assertEquals(0, input.starts)
        assertEquals(1, input.closes)
    }

    @Test fun shortTapIsDiscardedAndMinimumPressProducesOnlyLocalMonoWav() {
        for (frames in listOf(6399, 6400)) {
            val take = VoiceTake()
            var pending = frames
            val input = Synthetic {
                val count = minOf(it, pending)
                pending -= count
                if (pending == 0) take.release()
                count
            }
            val result = simulate(take, input)
            assertEquals(1, input.starts)
            assertEquals(1, input.closes)
            assertTrue(input.chunk!!.all { it == 0.toShort() })
            if (frames < 6400) assertSame(TakeResult.TooShort, result)
            else {
                val wav = (result as TakeResult.Ready).wav
                val bytes = wavePcm(wav, 16000)
                assertEquals(frames * 2, bytes.size)
                assertEquals(0x34, bytes[0].toInt())
                assertEquals(0x12, bytes[1].toInt())
                assertThrows(IllegalArgumentException::class.java) { wavePcm(wav, 24000) }
                // Validate the existing relay boundary without preparing or executing an HTTP call.
                assertEquals("speech", Form(Tool.Speech, "en", mapOf(Field.Source to "en"), wav).spec().fields.text("kind"))
            }
        }
    }

    @Test fun slidePauseAndAccountChangeDiscardLateAudio() {
        for (loss in listOf("slide", "pause", "permission", "changedAfterRelease")) {
            val take = VoiceTake()
            var valid = true
            var remaining = 12800
            val input = Synthetic {
                remaining -= it
                if (remaining <= 0) when (loss) {
                    "slide" -> { take.sliding = true; take.release() }
                    "pause" -> take.cancel()
                    "permission" -> valid = false
                    else -> { take.release(); valid = false }
                }
                it
            }
            assertSame(TakeResult.Dropped, simulate(take, input, { valid }))
            assertEquals(1, input.closes)
            assertTrue(input.chunk!!.all { it == 0.toShort() })
        }
    }

    @Test fun cancellationWhileWaitingForSamplesClosesSource() = runBlocking {
        val entered = CompletableDeferred<Unit>()
        val input = Synthetic { entered.complete(Unit); 0 }
        val job = launch { VoiceTake().capture({ true }, { 0L }, { input }) { } }
        entered.await()
        job.cancelAndJoin()
        assertEquals(1, input.closes)
        assertTrue(input.chunk!!.all { it == 0.toShort() })
    }

    @Test fun independentFrameAndElapsedLimits() {
        val full = Synthetic { it }
        val result = simulate(VoiceTake(), full) as TakeResult.Ready
        assertEquals(44 + 60 * 16000 * 2, result.wav.size)
        assertTrue(result.wav.size <= MAX_MEDIA)
        assertEquals(1, full.closes)
        var now = 0L
        val slow = Synthetic { now += 6000; it }
        val timed = simulate(VoiceTake(), slow, clock = { now }) as TakeResult.Ready
        assertEquals(10, slow.reads)
        assertEquals(1, slow.closes)
        assertEquals(6400 * 2, wavePcm(timed.wav, VOICE_RATE).size)
    }

    @Test fun failedOrRevokedCaptureCannotBecomeAClip() {
        for (failure in listOf("dead", "oversize", "denied", "error")) {
            val input = Synthetic {
                when (failure) {
                    "dead" -> -6
                    "oversize" -> it + 1
                    "denied" -> throw SecurityException()
                    else -> throw IOException()
                }
            }
            assertSame(TakeResult.Unavailable, simulate(VoiceTake(), input))
            assertEquals(1, input.closes)
        }
    }
}
