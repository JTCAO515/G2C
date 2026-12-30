package cn.go2china.android

import android.animation.ValueAnimator
import android.net.Uri
import android.widget.VideoView
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import kotlinx.coroutines.delay

/** Signed-out cold start only. An unavailable decoder must never block sign-in or SOS. */
@Composable
internal fun WelcomeIntro(zh: Boolean, language: String = if (zh) "zh" else "en", done: () -> Unit) {
    val locale = G2CLocale.normalize(language)
    BackHandler(onBack = done)
    val motion = remember { ValueAnimator.areAnimatorsEnabled() }
    var ended by remember { mutableStateOf(false) }
    LaunchedEffect(ended) {
        delay(when {
            !motion -> 300L
            ended -> 200L
            else -> 4650L
        })
        done()
    }
    Box(Modifier.fillMaxSize().background(Color(0xFFFCFCFC))) {
        Image(painterResource(R.drawable.tf105_seal), null, Modifier.size(124.dp).align(Alignment.Center))
        if (motion) AndroidView(
            factory = { context ->
                VideoView(context).apply {
                    setAudioFocusRequest(android.media.AudioManager.AUDIOFOCUS_NONE)
                    setOnPreparedListener { player ->
                        player.setVolume(0f, 0f)
                        start()
                    }
                    setOnCompletionListener { ended = true }
                    setOnErrorListener { _, _, _ -> ended = true; true }
                    setVideoURI(Uri.parse("android.resource://" + context.packageName + "/" + R.raw.tf105_splash))
                }
            },
            onRelease = { it.stopPlayback() },
            modifier = Modifier.align(Alignment.Center).fillMaxHeight(.7f).aspectRatio(9f / 16f),
        )
        Text("Go2China", Modifier.align(Alignment.TopCenter).padding(top = 62.dp),
            fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color(0xFF463549))
        TextButton(onClick = done, modifier = Modifier.align(Alignment.TopEnd).padding(10.dp).heightIn(min = 48.dp)) {
            Text(G2CCopy.skipButton(locale), color = Color(0xFF642966))
        }
    }
}
