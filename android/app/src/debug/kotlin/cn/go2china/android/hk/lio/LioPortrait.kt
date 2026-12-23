package cn.go2china.android.hk.lio

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.SurfaceTexture
import android.media.MediaPlayer
import android.view.Surface
import android.view.TextureView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.viewinterop.AndroidView
import cn.go2china.android.R
import java.io.IOException

@Composable
internal fun LioPortrait(state: Portrait, active: Boolean, modifier: Modifier) {
    val (image, clip) = when (state) {
        Portrait.Idle -> R.drawable.tf105g_idle to R.raw.tf105g_idle
        Portrait.Thinking -> R.drawable.tf105g_thinking to R.raw.tf105g_thinking
        Portrait.Searching -> R.drawable.tf105g_searching to R.raw.tf105g_searching
        Portrait.Speaking -> R.drawable.tf105g_speaking to R.raw.tf105g_speaking
    }
    Box(modifier.clip(CircleShape)) {
        Image(painterResource(image), null, Modifier.fillMaxSize())
        if (active && ValueAnimator.areAnimatorsEnabled()) {
            key(clip) {
                AndroidView(factory = { PortraitVideo(it, clip) }, modifier = Modifier.fillMaxSize(),
                    onRelease = { it.releaseVideo() })
            }
        }
    }
}

// A single muted local player. The matching still stays visible until the first frame or if decoding fails.
private class PortraitVideo(context: Context, private val clip: Int) :
    TextureView(context), TextureView.SurfaceTextureListener {
    private var player: MediaPlayer? = null

    init {
        isOpaque = false
        alpha = 0f
        surfaceTextureListener = this
    }

    override fun onSurfaceTextureAvailable(texture: SurfaceTexture, width: Int, height: Int) {
        val video = MediaPlayer()
        player = video
        try {
            resources.openRawResourceFd(clip).use {
                video.setDataSource(it.fileDescriptor, it.startOffset, it.length)
            }
            val surface = Surface(texture)
            try { video.setSurface(surface) } finally { surface.release() }
            video.setVolume(0f, 0f)
            video.isLooping = true
            video.setOnPreparedListener { if (player === it) it.start() }
            video.setOnInfoListener { source, what, _ ->
                if (source === player && what == MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START) alpha = 1f
                false
            }
            video.setOnErrorListener { source, _, _ ->
                if (source === player) releaseVideo()
                true
            }
            video.prepareAsync()
        } catch (_: IOException) {
            releaseVideo()
        }
    }

    fun releaseVideo() {
        alpha = 0f
        player?.release()
        player = null
    }

    override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
        releaseVideo()
        return true
    }
    override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) = Unit
    override fun onSurfaceTextureUpdated(surface: SurfaceTexture) = Unit
}
