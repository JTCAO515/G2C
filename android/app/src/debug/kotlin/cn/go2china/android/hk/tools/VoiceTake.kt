package cn.go2china.android.hk.tools

import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import java.io.Closeable
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** A nonblocking, mono PCM16 source. Owned exclusively by the capture coroutine. */
internal interface VoiceSource : Closeable {
    fun start()
    fun read(samples: ShortArray, limit: Int): Int
}

internal sealed interface TakeResult {
    class Ready(val wav: ByteArray) : TakeResult
    data object TooShort : TakeResult
    data object Dropped : TakeResult
    data object Unavailable : TakeResult
}

internal const val VOICE_RATE = 16000
private const val MAX_FRAMES = VOICE_RATE * 60
private const val MIN_FRAMES = VOICE_RATE * 4 / 10
private const val HEADER = 44

/** One press, one writer. A release can only produce a local preview. Cancellation always wins. */
internal class VoiceTake {
    @Volatile private var released = false
    @Volatile private var cancelled = false
    @Volatile var sliding = false
    val discarded get() = cancelled
    val held get() = !cancelled && !released

    fun cancel() { cancelled = true }
    fun release() {
        if (sliding) cancel()
        released = true
    }

    suspend fun capture(
        permitted: () -> Boolean,
        nowMs: () -> Long,
        source: () -> VoiceSource,
        progress: (Int) -> Unit,
    ): TakeResult {
        if (!held || !permitted()) return TakeResult.Dropped
        val pcm = ByteArray(HEADER + MAX_FRAMES * 2)
        val wave = ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN)
        wave.position(HEADER)
        val chunk = ShortArray(640)
        var frames = 0
        try {
            source().use { input ->
                currentCoroutineContext().ensureActive()
                if (!held || !permitted()) return TakeResult.Dropped
                input.start()
                val start = nowMs()
                var shown = -1
                while (frames < MAX_FRAMES && !released) {
                    currentCoroutineContext().ensureActive()
                    if (cancelled || !permitted()) return TakeResult.Dropped
                    val elapsed = nowMs() - start
                    if (elapsed >= 60000) break
                    val seconds = (elapsed / 1000).toInt()
                    if (seconds != shown) {
                        progress(seconds)
                        shown = seconds
                    }
                    val limit = minOf(chunk.size, MAX_FRAMES - frames)
                    val count = input.read(chunk, limit)
                    if (count !in 0..limit) return TakeResult.Unavailable
                    if (count == 0) {
                        delay(10)
                    } else {
                        for (i in 0 until count) wave.putShort(chunk[i])
                        frames += count
                    }
                }
            }
            currentCoroutineContext().ensureActive()
            if (cancelled || sliding || !permitted()) return TakeResult.Dropped
            if (frames < MIN_FRAMES) return TakeResult.TooShort
            val size = frames * 2
            wave.rewind()
            wave.put("RIFF".toByteArray()).putInt(36 + size).put("WAVEfmt ".toByteArray())
                .putInt(16).putShort(1).putShort(1).putInt(VOICE_RATE).putInt(VOICE_RATE * 2)
                .putShort(2).putShort(16).put("data".toByteArray()).putInt(size)
            return TakeResult.Ready(pcm.copyOf(HEADER + size))
        } catch (_: IOException) {
            return TakeResult.Unavailable
        } catch (_: SecurityException) {
            return TakeResult.Unavailable
        } finally {
            pcm.fill(0)
            chunk.fill(0)
        }
    }
}
