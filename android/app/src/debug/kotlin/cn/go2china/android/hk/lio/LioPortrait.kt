package cn.go2china.android.hk.lio

import androidx.compose.animation.Crossfade
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import cn.go2china.android.R

/**
 * Lightweight Compose Lio portrait using high-resolution still frames with smooth crossfade
 * (replaces inline `TextureView + MediaPlayer` decoder in chat header to avoid IME jank and
 * hardware codec contention on mid-range Android devices).
 */
@Composable
internal fun LioPortrait(state: Portrait, @Suppress("UNUSED_PARAMETER") active: Boolean, modifier: Modifier) {
    val image = when (state) {
        Portrait.Idle -> R.drawable.tf105g_idle
        Portrait.Thinking -> R.drawable.tf105g_thinking
        Portrait.Searching -> R.drawable.tf105g_searching
        Portrait.Speaking -> R.drawable.tf105g_speaking
    }
    Box(modifier.clip(CircleShape)) {
        Crossfade(targetState = image, label = "Lio portrait") { drawableId ->
            Image(painterResource(drawableId), contentDescription = "Lio", modifier = Modifier.fillMaxSize())
        }
    }
}
