package cn.go2china.android.hk.tools.picks

import android.graphics.BitmapFactory
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

private enum class Palette(val ink: Color, val wash: Brush) {
    Stay(Color(0xFF6E4218), Brush.linearGradient(listOf(Color(0xFFF7EDE0), Color(0xFFEDE0CC)))),
    Food(Color(0xFF8C2C20), Brush.linearGradient(listOf(Color(0xFFFAEDE6), Color(0xFFF2D9CC)))),
    Sight(Color(0xFF15624D), Brush.linearGradient(listOf(Color(0xFFE6F2EB), Color(0xFFD6E8E0)))),
}

private val Pick.palette get() = when (category) {
    Category.Hotels -> Palette.Stay
    Category.Food -> Palette.Food
    else -> Palette.Sight
}

@Composable
private fun Emblem(palette: Palette, diameter: Dp) {
    Canvas(Modifier.size(diameter).background(palette.ink.copy(alpha = .11f), CircleShape).padding(diameter * .21f)) {
        val unit = size.width / 24
        val ink = palette.ink
        val stroke = Stroke(unit * 1.9f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        fun line(x: Int, y: Int, endX: Int, endY: Int) {
            drawLine(ink, Offset(x * unit, y * unit), Offset(endX * unit, endY * unit), stroke.width, stroke.cap)
        }
        when (palette) {
            Palette.Stay -> {
                line(2, 5, 2, 19)
                line(2, 15, 22, 15)
                line(22, 11, 22, 19)
                drawCircle(ink, 2.6f * unit, Offset(7 * unit, 10 * unit))
                drawRoundRect(ink, Offset(11 * unit, 8 * unit), Size(11 * unit, 7 * unit), CornerRadius(2 * unit))
            }
            Palette.Food -> {
                for (x in listOf(3, 7, 11)) line(x, 2, x, 9)
                line(3, 9, 11, 9)
                line(7, 9, 7, 22)
                line(20, 2, 20, 22)
                line(20, 2, 16, 12)
                line(16, 12, 20, 12)
            }
            Palette.Sight -> {
                drawRoundRect(ink, Offset(2 * unit, 6 * unit), Size(20 * unit, 15 * unit),
                    CornerRadius(3 * unit), style = stroke)
                drawCircle(ink, 4 * unit, Offset(12 * unit, 13 * unit), style = stroke)
                line(9, 3, 15, 3)
            }
        }
    }
}

@Composable
private fun rememberArtwork(place: Pick): ImageBitmap? {
    val assets = LocalContext.current.assets
    val file = place.thumbnail ?: return null
    val image by produceState<ImageBitmap?>(null, file) {
        value = withContext(Dispatchers.IO) {
            try {
                assets.open("tf105h/PlaceThumbs/$file").use { BitmapFactory.decodeStream(it)?.asImageBitmap() }
            } catch (_: IOException) {
                null // An absent or unreadable illustration uses the same editorial card.
            }
        }
    }
    return image
}

@Composable
private fun Artwork(place: Pick, zh: Boolean, height: Dp, editorial: @Composable () -> Unit) {
    val bitmap = rememberArtwork(place)
    if (bitmap == null) editorial() else Box(Modifier.fillMaxWidth().height(height)) {
        Image(bitmap, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        Text(if (zh) "示意图" else "Illustration",
            Modifier.align(Alignment.BottomStart).padding(6.dp).background(Color.Black.copy(alpha = .72f), CircleShape)
                .padding(horizontal = 8.dp, vertical = 3.dp), color = Color.White, style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
internal fun PickCard(place: Pick, zh: Boolean, modifier: Modifier = Modifier, preview: Boolean = false, open: (() -> Unit)? = null) {
    val palette = place.palette
    val type = MaterialTheme.typography
    val compact = preview && LocalDensity.current.fontScale < 1.3f
    val shape = RoundedCornerShape(if (preview) 16.dp else 20.dp)
    Surface(modifier, shape, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Column(if (open != null) Modifier.clickable(onClick = open) else Modifier) {
            Artwork(place, zh, if (preview) 82.dp else 164.dp) {
                Row(Modifier.fillMaxWidth().background(palette.wash).padding(if (preview) 9.dp else 16.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Emblem(palette, if (preview) 24.dp else 42.dp)
                    Column(Modifier.weight(1f)) {
                        Text(kinds.getValue(place.kind)(zh), color = palette.ink,
                            style = if (preview) type.labelMedium else type.titleMedium)
                        if (!preview && place.band != null) {
                            Text(cities.getValue(place.city)(zh), color = palette.ink, style = type.bodySmall)
                        }
                    }
                    Text(place.guidePrice(zh) ?: cities.getValue(place.city)(zh), color = palette.ink,
                        style = if (preview) type.labelSmall else type.labelLarge, modifier = Modifier.widthIn(max = if (preview) 94.dp else 122.dp))
                }
            }
            Column(Modifier.padding(if (preview) 11.dp else 16.dp), verticalArrangement = Arrangement.spacedBy(if (preview) 3.dp else 7.dp)) {
                Text(place.name(zh), fontWeight = FontWeight.Bold, style = if (preview) type.titleSmall else type.headlineMedium,
                    fontFamily = if (preview) FontFamily.Default else FontFamily.Serif,
                    maxLines = if (compact) 1 else Int.MAX_VALUE, overflow = TextOverflow.Ellipsis)
                Text(place.name(!zh), color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = if (preview) type.bodySmall else type.bodyLarge,
                    maxLines = if (compact) 1 else Int.MAX_VALUE, overflow = TextOverflow.Ellipsis)
                if (place.thumbnail != null) {
                    val city = cities.getValue(place.city)(zh)
                    Text(if (preview) city else "$city · ${kinds.getValue(place.kind)(zh)}",
                        color = palette.ink, style = type.labelMedium)
                }
                Text(place.intro(zh), style = if (preview) type.bodySmall else type.bodyLarge,
                    maxLines = if (compact) 2 else Int.MAX_VALUE, overflow = TextOverflow.Ellipsis)
                if (!preview && open != null) {
                    Row(Modifier.padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(if (zh) "查看详情" else "View details", color = MaterialTheme.colorScheme.primary, style = type.labelLarge)
                        Icon(Icons.AutoMirrored.Filled.ArrowForward, null, Modifier.padding(start = 6.dp).size(16.dp),
                            tint = MaterialTheme.colorScheme.primary)
                    }
                }
            }
        }
    }
}

@Composable
internal fun Alternative(place: Pick, first: Pick, zh: Boolean, open: () -> Unit) {
    Surface(onClick = open, shape = RoundedCornerShape(18.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            val bitmap = rememberArtwork(place)
            Box(Modifier.width(if (place.thumbnail == null) 38.dp else 80.dp)) {
                if (bitmap == null) Emblem(place.palette, 38.dp)
                else Image(bitmap, null, Modifier.fillMaxWidth().height(76.dp), contentScale = ContentScale.Crop)
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(place.name(zh), style = MaterialTheme.typography.titleMedium)
                Text(place.name(!zh), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                val caption = listOfNotNull(cities.getValue(place.city)(zh), place.guidePrice(zh) ?: kinds.getValue(place.kind)(zh),
                    place.comparison(first, zh))
                Text(caption.joinToString(" · "), style = MaterialTheme.typography.labelMedium, color = place.palette.ink)
                if (bitmap != null) {
                    Text(if (zh) "示意图" else "Illustration", style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Icon(Icons.AutoMirrored.Filled.ArrowForward, null, Modifier.size(17.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
