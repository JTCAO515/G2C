package cn.go2china.android.hk.tools

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.AudioFormat
import android.media.AudioTrack
import android.net.Uri
import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import cn.go2china.android.hk.core.HkClient
import java.io.ByteArrayOutputStream
import java.io.IOException

internal fun readForm(resolver: ContentResolver, tool: Tool, language: String, values: Map<Field, String>, uri: Uri?): Form {
    if (!tool.usesPhoto && tool != Tool.Speech) return Form(tool, language, values)
    requireNotNull(uri)
    require(uri.scheme == ContentResolver.SCHEME_CONTENT)
    val limit = if (tool.usesPhoto) 12 * 1024 * 1024 else MAX_MEDIA
    val bytes = (resolver.openInputStream(uri) ?: throw IOException()).use { stream ->
        val out = ByteArrayOutputStream()
        val buffer = ByteArray(16384)
        while (true) {
            val n = stream.read(buffer)
            if (n == -1) break
            require(n > 0 && out.size() + n <= limit)
            out.write(buffer, 0, n)
        }
        out.toByteArray()
    }
    if (tool == Tool.Speech) return Form(tool, language, values, bytes)
    val opt = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opt)
    require(opt.outMimeType in setOf("image/jpeg", "image/png"))
    require(opt.outHeight in 15..16384 && opt.outWidth in 15..16384)
    opt.inJustDecodeBounds = false
    while (maxOf(opt.outHeight, opt.outWidth) > 2048 * opt.inSampleSize.coerceAtLeast(1)) {
        opt.inSampleSize = opt.inSampleSize.coerceAtLeast(1) * 2
    }
    // Re-encode pixels only. Never forward filenames, EXIF coordinates, URI or the original file.
    val bmp = requireNotNull(BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opt))
    return try {
        val jpeg = ByteArrayOutputStream()
        require(bmp.compress(Bitmap.CompressFormat.JPEG, 80, jpeg))
        Form(tool, language, values, jpeg.toByteArray(), bmp.width to bmp.height)
    } finally {
        bmp.recycle()
    }
}

@Composable
internal fun PlaySpeech(client: HkClient, pcm: ByteArray, zh: Boolean) {
    var track by remember(pcm) { mutableStateOf<AudioTrack?>(null) }
    var failed by remember(pcm) { mutableStateOf(false) }
    DisposableEffect(pcm, client) { onDispose { track?.release() } }
    Button(onClick = {
        if (client.isCurrent()) {
            track?.release()
            track = null
            try {
                val format = AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(24000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build()
                val output = AudioTrack.Builder().setAudioFormat(format).setTransferMode(AudioTrack.MODE_STATIC)
                    .setBufferSizeInBytes(pcm.size).build()
                track = output
                failed = output.write(pcm, 0, pcm.size) != pcm.size
                if (!failed && client.isCurrent()) output.play()
            } catch (_: UnsupportedOperationException) {
                failed = true
            } catch (_: IllegalStateException) {
                failed = true
            }
        }
    }) { Text(if (zh) "播放" else "Play") }
    if (failed) Text(if (zh) "无法播放" else "Playback unavailable")
}
