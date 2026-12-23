package cn.go2china.android.hk.tools

import android.Manifest
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.SystemClock
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlinx.coroutines.*
import java.io.IOException

/** Constructed on IO only after a user press and a fresh permission/session check. */
private class Microphone(private val owner: ComponentActivity, private val allowed: () -> Boolean) : VoiceSource {
    private var device: AudioRecord? = null

    override fun start() {
        try {
            val format = AudioFormat.Builder().setSampleRate(VOICE_RATE)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build()
            if (!allowed() || owner.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                throw SecurityException()
            }
            val recorder = AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.MIC)
                .setAudioFormat(format).setBufferSizeInBytes(VOICE_RATE).build()
            device = recorder
            if (recorder.state != AudioRecord.STATE_INITIALIZED || recorder.sampleRate != VOICE_RATE ||
                recorder.channelCount != 1 || recorder.audioFormat != AudioFormat.ENCODING_PCM_16BIT) {
                throw IOException("Unsupported audio input")
            }
            // Opening a device may block. A previous release or background transition must still win.
            if (!allowed()) throw SecurityException()
            recorder.startRecording()
            if (recorder.recordingState != AudioRecord.RECORDSTATE_RECORDING) throw IOException("Cannot record")
        } catch (e: IllegalArgumentException) {
            throw IOException("Unsupported input format", e)
        } catch (e: UnsupportedOperationException) {
            throw IOException("Unsupported microphone", e)
        } catch (e: IllegalStateException) {
            throw IOException("Microphone unavailable", e)
        }
    }

    override fun read(samples: ShortArray, limit: Int) =
        checkNotNull(device).read(samples, 0, limit, AudioRecord.READ_NON_BLOCKING)

    override fun close() {
        val recorder = device ?: return
        try {
            if (recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING) recorder.stop()
        } catch (e: IllegalStateException) {
            throw IOException("Recording interrupted", e)
        } finally {
            recorder.release()
        }
    }
}

@Composable
internal fun Toolkit.VoiceInput(source: String, enabled: Boolean, clip: Media?, change: (Media?) -> Unit) {
    // The probe does not even register a permission launcher or inspect microphone permissions.
    if (nav.isProbe) {
        Note(t("离线演示不使用麦克风。语音文件只能在本机导入，翻译请使用文字。",
            "The microphone is off. Audio files stay local. Use text for sample translations."))
        MediaPicker(false, enabled, clip, onChange = change)
        return
    }
    var file by remember { mutableStateOf(false) }
    Tabs(listOf(t("按住说话", "Hold to talk"), t("语音文件", "Audio file")), if (file) 1 else 0) {
        if (enabled && file != (it == 1)) {
            change(null)
            file = it == 1
        }
    }
    if (file) MediaPicker(false, enabled, clip, onChange = change)
    else if (nav.canSendToLio) key(source) { HoldButton(source, enabled, clip, change) }
    else LaunchedEffect(clip) { if (clip != null) change(null) }
}

@Composable
private fun Toolkit.HoldButton(source: String, enabled: Boolean, clip: Media?, change: (Media?) -> Unit) {
    val activity = LocalActivity.current as ComponentActivity
    val lifecycle = activity.lifecycle
    val scope = rememberCoroutineScope()
    val changed by rememberUpdatedState(change)
    val latest by rememberUpdatedState(clip)
    val available by rememberUpdatedState(enabled)
    var active by remember { mutableStateOf<VoiceTake?>(null) }
    var seconds by remember { mutableIntStateOf(0) }
    var sliding by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf<String?>(null) }
    var denied by remember { mutableStateOf(false) }
    fun hasPermission() = activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    var granted by remember { mutableStateOf(hasPermission()) }
    var foreground by remember { mutableStateOf(lifecycle.currentState == Lifecycle.State.RESUMED) }
    fun permitted() = !nav.isProbe && available && foreground && nav.canSendToLio && client.isCurrent() && hasPermission()
    fun discard() {
        active?.cancel()
        active = null
        sliding = false
        if (latest != null && available) {
            latest?.bytes?.fill(0)
            changed(null)
        }
    }
    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> {
                    granted = hasPermission()
                    foreground = true
                }
                Lifecycle.Event.ON_PAUSE, Lifecycle.Event.ON_STOP, Lifecycle.Event.ON_DESTROY -> {
                    foreground = false
                    discard()
                }
                else -> Unit
            }
        }
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
            active?.cancel()
            if (available) latest?.bytes?.fill(0)
        }
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        // A permission result never resumes a gesture or starts recording.
        granted = allowed && hasPermission()
        denied = !granted
    }
    Note(t("只在按住时录音，最多 60 秒。松手后留在本机，确认发送才会上传。",
        "Hold for up to 60 seconds. Audio stays in memory until you confirm and send."))
    if (!granted) {
        if (denied) Note(t("麦克风权限未开启。仍可打字或导入语音文件。", "Microphone access denied. You can still type or import audio."))
        OutlinedButton(onClick = {
            if (enabled && client.isCurrent() && nav.canSendToLio && lifecycle.currentState == Lifecycle.State.RESUMED) {
                permission.launch(Manifest.permission.RECORD_AUDIO)
            }
        }, enabled = enabled) { Text(t("允许使用麦克风", "Allow microphone access")) }
        return
    }
    fun begin(): VoiceTake? {
        if (active != null || !permitted()) return null
        discard()
        notice = null
        seconds = 0
        val take = VoiceTake()
        active = take
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                take.capture(::permitted, SystemClock::elapsedRealtime,
                    { Microphone(activity) { take.held && permitted() } }) { time ->
                    scope.launch { if (active === take) seconds = time }
                }
            }
            if (active !== take || take.discarded || !permitted()) {
                if (result is TakeResult.Ready) result.wav.fill(0)
                if (active === take) {
                    discard()
                    granted = hasPermission()
                    notice = t("录音已取消", "Recording cancelled")
                }
                return@launch
            }
            active = null
            sliding = false
            when (result) {
                is TakeResult.Ready -> changed(Media(result.wav))
                TakeResult.Dropped -> notice = t("录音已取消", "Recording cancelled")
                TakeResult.TooShort -> notice = t("请按住至少 0.4 秒", "Hold for at least 0.4 seconds")
                TakeResult.Unavailable -> notice = t("暂时无法录音，可以打字或选择文件。", "Recording unavailable. Type or choose a file.")
            }
        }
        return take
    }
    val spoken = if (source == "zh") "中文" else "English"
    val label = when {
        active == null -> t("按住说话", "Hold to talk") + " · $spoken"
        sliding -> t("松开取消", "Release to cancel")
        else -> t("● 录音中 $seconds 秒 · 上滑取消", "● Recording $seconds s · Slide up to cancel")
    }
    Surface(modifier = Modifier.fillMaxWidth().heightIn(min = 64.dp)
        .semantics {
            role = Role.Button
            if (!enabled) disabled()
            onClick(label = if (active == null) t("开始录音", "Start recording") else t("停止录音", "Stop recording")) {
                if (enabled) active?.release() ?: begin()
                enabled
            }
        }
        .pointerInput(enabled, source) {
            if (enabled) awaitEachGesture {
                val down = awaitFirstDown()
                val take = begin()
                if (take != null) {
                    down.consume()
                    var finished = false
                    try {
                        while (true) {
                            val event = awaitPointerEvent()
                            val touch = event.changes.singleOrNull() ?: break
                            if (touch.id != down.id || touch.isConsumed || active !== take) break
                            sliding = touch.position.y - down.position.y < -70.dp.toPx()
                            take.sliding = sliding
                            touch.consume()
                            if (!touch.pressed) {
                                take.release()
                                finished = true
                                break
                            }
                        }
                    } finally {
                        if (!finished && active === take) discard()
                    }
                }
            }
        },
        shape = RoundedCornerShape(20.dp),
        color = if (active == null) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.errorContainer) {
        Box(Modifier.padding(12.dp), contentAlignment = Alignment.Center) { Text(label) }
    }
    notice?.let { Note(it) }
    if (active != null) {
        TextButton(onClick = { discard() }) { Text(t("取消录音", "Cancel recording")) }
    } else if (clip != null) {
        val duration = (clip.bytes.size - 44 + VOICE_RATE * 2 - 1) / (VOICE_RATE * 2)
        Note(t("已录 $duration 秒，等待发送", "$duration s recorded · Ready to send"))
        TextButton(onClick = { discard() }, enabled = enabled) { Text(t("删除录音", "Discard recording")) }
    }
}
