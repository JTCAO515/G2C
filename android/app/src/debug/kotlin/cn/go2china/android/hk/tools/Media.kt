package cn.go2china.android.hk.tools

import android.content.ActivityNotFoundException
import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.AudioFormat
import android.media.AudioTrack
import android.media.ExifInterface
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.ByteArrayOutputStream
import java.io.IOException

internal class Media(val bytes: ByteArray, val dimensions: Pair<Int, Int>? = null, val preview: Bitmap? = null, val example: Boolean = false)
private sealed interface Source {
    class File(val uri: Uri) : Source
    class Camera(val bitmap: Bitmap) : Source
    class Example(val load: () -> Media) : Source
}

private suspend fun readMedia(resolver: ContentResolver, source: Source, photo: Boolean): Media {
    val job = currentCoroutineContext()
    val bitmap = when (source) {
        is Source.Example -> return source.load()
        is Source.Camera -> source.bitmap
        is Source.File -> {
            require(source.uri.scheme == ContentResolver.SCHEME_CONTENT)
            val limit = if (photo) 12 * 1024 * 1024 else MAX_MEDIA
            val bytes = (resolver.openInputStream(source.uri) ?: throw IOException()).use { stream ->
                val out = ByteArrayOutputStream()
                val buffer = ByteArray(16384)
                while (true) {
                    job.ensureActive()
                    val n = stream.read(buffer)
                    if (n == -1) break
                    require(n > 0 && out.size() + n <= limit)
                    out.write(buffer, 0, n)
                }
                out.toByteArray()
            }
            if (!photo) {
                wavePcm(bytes, 16000)
                return Media(bytes)
            }
            val opt = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opt)
            require(opt.outMimeType in setOf("image/jpeg", "image/png"))
            opt.inSampleSize = photoSample(opt.outWidth, opt.outHeight)
            opt.inJustDecodeBounds = false
            val orientation = if (opt.outMimeType == "image/jpeg")
                ExifInterface(bytes.inputStream()).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1) else 1
            job.ensureActive()
            val raw = requireNotNull(BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opt))
            if (orientation in 2..8) {
                try {
                    job.ensureActive()
                    val transform = Matrix().apply {
                        postRotate(when (orientation) { 3, 4 -> 180f; 5, 6 -> 90f; 7, 8 -> 270f; else -> 0f })
                        if (orientation in listOf(2, 4, 5, 7)) postScale(-1f, 1f)
                    }
                    Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, transform, true)
                } finally {
                    raw.recycle()
                }
            } else raw
        }
    }
    return try {
        job.ensureActive()
        val w = bitmap.width
        val h = bitmap.height
        require(w in 15..2048 && h in 15..2048 && w * h >= 3072)
        // The outgoing JPEG has pixels only, never EXIF, an original URI or a filename.
        val jpeg = ByteArrayOutputStream()
        require(bitmap.compress(Bitmap.CompressFormat.JPEG, 80, jpeg) && jpeg.size() <= MAX_MEDIA)
        job.ensureActive()
        val bytes = jpeg.toByteArray()
        val sample = BitmapFactory.Options().apply { inSampleSize = if (maxOf(w, h) > 1024) 2 else 1 }
        Media(bytes, w to h, requireNotNull(BitmapFactory.decodeByteArray(bytes, 0, bytes.size, sample)))
    } finally {
        if (source is Source.File) bitmap.recycle()
    }
}

@Composable
internal fun Toolkit.MediaPicker(
    photo: Boolean, enabled: Boolean, picked: Media?, example: (() -> Media)? = null,
    extraExamples: List<Pair<String, () -> Media>> = emptyList(),
    onChange: (Media?) -> Unit,
) {
    val resolver = LocalContext.current.contentResolver
    val scope = rememberCoroutineScope()
    val generation = remember { Selection() }
    val decoder = remember { Mutex() }
    var pending by remember { mutableStateOf<Job?>(null) }
    var failure by remember { mutableStateOf(false) }
    DisposableEffect(Unit) {
        onDispose {
            generation.replace()
            pending?.cancel()
            pending = null
        }
    }
    fun replace(source: Source?) {
        val ticket = generation.replace()
        pending?.cancel()
        pending = null
        failure = false
        onChange(null)
        if (source == null) return
        pending = scope.launch {
            // Cancellation can arrive during a blocking provider read or native bitmap decode.
            val media = try {
                withContext(Dispatchers.IO) { decoder.withLock { readMedia(resolver, source, photo) } }
            } catch (_: IOException) {
                null
            } catch (_: SecurityException) {
                null
            } catch (_: IllegalArgumentException) {
                null
            }
            ensureActive()
            if (generation.accepts(ticket) && client.isCurrent()) {
                pending = null
                failure = media == null
                onChange(media)
            }
        }
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null && client.isCurrent()) replace(Source.File(uri))
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicturePreview()) { bmp ->
        if (bmp != null && client.isCurrent()) replace(Source.Camera(bmp))
    }
    fun launch(open: () -> Unit) {
        try {
            open()
        } catch (_: ActivityNotFoundException) {
            failure = true
        } catch (_: SecurityException) {
            failure = true
        }
    }
    if (nav.isProbe && example != null) {
        OutlinedButton({ replace(Source.Example(example)) }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
            Text(t("使用示例图片", "Use sample image"))
        }
        for ((label, loader) in extraExamples) {
            OutlinedButton({ replace(Source.Example(loader)) }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                Text(label)
            }
        }
        Note(t("示例回包仅适用于示例图。自选图片只在本机处理。", "Sample replies only match the sample image. Personal photos stay on device."))
    }
    picked?.preview?.let {
        Image(it.asImageBitmap(), t("待处理照片", "Selected photo"),
            Modifier.fillMaxWidth().heightIn(max = 240.dp).clip(RoundedCornerShape(20.dp)))
    }
    if (!photo && picked != null) Text(t("已选语音", "Audio ready") + " · " + (picked.bytes.size - 44 + 31999) / 32000 + " s")
    if (pending != null) LinearProgressIndicator(Modifier.fillMaxWidth())
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (photo && !nav.isProbe) OutlinedButton({ launch { camera.launch(null) } }, Modifier.weight(1f), enabled = enabled) {
            Text(t("拍照", "Camera"))
        }
        Button({ launch { picker.launch(if (photo) "image/*" else "audio/*") } }, Modifier.weight(1f), enabled = enabled) {
            Text(if (!photo) t("选择语音文件", "Choose audio") else if (picked != null || pending != null)
                t("换图", "Replace") else t("从相册选", "Photos"))
        }
    }
    if (pending != null || picked != null) TextButton(onClick = { replace(null) }, enabled = enabled) {
        Text(if (pending == null) t("移除", "Remove") else t("取消读取", "Cancel loading"))
    }
    if (failure) Text(t("无法读取，请检查格式、大小或更换文件。", "Couldn’t load it. Check the size and format or choose another file."),
        color = MaterialTheme.colorScheme.error)
    Note(if (photo && nav.isProbe) t("相册支持 JPEG 或 PNG，最多 12 MiB。", "Choose a JPEG or PNG up to 12 MiB.")
        else if (photo) t("相机使用缩略图。小字请从相册选 JPEG 或 PNG，最多 12 MiB。", "Camera uses a thumbnail. For small print choose a JPEG or PNG up to 12 MiB.")
        else t("16 kHz 单声道 PCM16 WAV，最多 60 秒。", "16 kHz mono PCM16 WAV, up to 60 seconds."))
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
