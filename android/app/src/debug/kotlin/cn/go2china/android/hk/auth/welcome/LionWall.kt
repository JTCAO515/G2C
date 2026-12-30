package cn.go2china.android.hk.auth

import android.animation.ValueAnimator
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.*
import cn.go2china.android.R
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt
import kotlin.random.Random

// Seven rows, index modulo seven. Keep the phase continuous while editing fields.
@Composable
internal fun LionWall(dense: Boolean) {
    val resources = LocalContext.current.resources
    val images by produceState<List<ImageBitmap>>(emptyList(), resources) {
        value = withContext(Dispatchers.IO) {
            // Downsample 42 login wall JPEGs with inSampleSize=4 + RGB_565 to keep heap < 15 MB (prevents OOM).
            val opts = BitmapFactory.Options().apply {
                inSampleSize = 4
                inPreferredConfig = Bitmap.Config.RGB_565
            }
            photos.mapNotNull { resId -> BitmapFactory.decodeResource(resources, resId, opts)?.asImageBitmap() }
        }
    }
    val drift = if (ValueAnimator.areAnimatorsEnabled()) {
        rememberInfiniteTransition(label = "Travel photos").animateFloat(
            0f, 1f, infiniteRepeatable(tween(82667, easing = LinearEasing)), label = "Photo position")
    } else null
    Box(
        Modifier.fillMaxSize().clipToBounds().background(Color(0xff141414)).drawWithCache {
            val step = 124.dp.toPx()
            val loop = 6 * step
            val width = 112.dp.toPx()
            val height = 134.dp.toPx()
            val radius = CornerRadius(14.dp.toPx())
            val tile = Path().apply { addRoundRect(RoundRect(Rect(Offset.Zero, Size(width, height)), radius)) }
            val dstSize = IntSize(width.roundToInt(), height.roundToInt())
            val dark = Color(0xff0c080e)
            val mask = if (dense) Brush.verticalGradient(
                0f to dark.copy(.45f), .18f to dark.copy(.55f), .4f to dark.copy(.8f), 1f to dark.copy(.92f)
            ) else Brush.verticalGradient(
                0f to Color.Black.copy(.15f), .22f to Color.Transparent, .52f to dark.copy(.72f), 1f to dark.copy(.9f)
            )
            onDrawBehind {
                val cycle = drift?.value ?: 0f
                val tiles = images
                if (tiles.isNotEmpty()) rotate(-10f) {
                    val columns = (size.width / step).toInt() + 5
                    val extent = (size.height / 146.dp.toPx() / 2).toInt() + 2
                    for (line in -extent..extent) {
                        val row = Math.floorMod(3 + line, 7)
                        val phase = (cycle + row / 7f) % 1f
                        val left = center.x - 380.dp.toPx() - loop * (if (row % 2 == 0) phase else 1 - phase)
                        val top = center.y - height / 2 + line * 146.dp.toPx()
                        val first = ((-size.height * .1f - left) / step).toInt() - 1
                        for (col in first..first + columns) {
                            val idx = (row + 7 * Math.floorMod(col, 6)) % tiles.size
                            val image = tiles[idx]
                            translate(left + col * step, top) {
                                clipPath(tile) {
                                    drawImage(image, dstSize = dstSize)
                                }
                            }
                        }
                    }
                }
                drawRect(mask)
            }
        },
    )
}

// Geometry follows LioSignInAEyelids on the 2048-point original, scaled to the shared head.
@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun SignInLion(size: Dp, privacy: Boolean = false) {
    val motion = ValueAnimator.areAnimatorsEnabled()
    val floating = if (motion) rememberInfiniteTransition(label = "Lio").animateFloat(
        -5f, 5f, infiniteRepeatable(tween(2100, easing = FastOutSlowInEasing), RepeatMode.Reverse),
        label = "Float") else null
    var blinking by remember { mutableStateOf(false) }
    var mood by remember { mutableIntStateOf(0) }
    LaunchedEffect(motion, privacy) {
        blinking = false
        while (motion && !privacy) {
            delay(Random.nextLong(2400, 5600))
            blinking = true
            delay(130)
            blinking = false
        }
    }
    LaunchedEffect(mood) {
        if (mood != 0) {
            delay(if (mood == 1) 1400 else 2200)
            mood = 0
        }
    }
    val closed by animateFloatAsState(when {
        privacy || blinking -> 1f
        mood != 0 -> .5f
        else -> 0f
    }, tween(110), label = "Eyelids")
    Box(Modifier.size(size).graphicsLayer {
        translationY = (floating?.value ?: 0f).dp.toPx()
        rotationZ = if (motion && !privacy && mood == 2) -8f else 0f
    }.combinedClickable(onClick = { mood = 1 }, onLongClick = { mood = 2 })) {
        Image(painterResource(R.drawable.tf105_lio_head), "Lio", Modifier.fillMaxSize())
        Canvas(Modifier.fillMaxSize()) {
            val unit = this.size.width / 2048
            if (mood == 2 && !privacy) for (x in listOf(470f, 1578f)) {
                val center = Offset(x * unit, 1530 * unit)
                drawCircle(Brush.radialGradient(listOf(Color(0xbcff7b8a), Color.Transparent), center, 120 * unit),
                    120 * unit, center)
            }
            if (closed > 0f) for (x in listOf(640f, 1417f)) {
                val eye = Rect((x - 162) * unit, 1071 * unit, (x + 162) * unit, 1375 * unit)
                clipPath(Path().apply { addOval(eye) }) {
                    val bottom = eye.top + closed * eye.height
                    drawRect(Brush.verticalGradient(listOf(Color(0xffe5403f), Color(0xff9e1219)), eye.top, bottom),
                        eye.topLeft, Size(eye.width, bottom - eye.top))
                    drawLine(Color(0xfffff6ec), Offset(eye.left, bottom), Offset(eye.right, bottom), 20 * unit)
                }
            }
        }
    }
}
