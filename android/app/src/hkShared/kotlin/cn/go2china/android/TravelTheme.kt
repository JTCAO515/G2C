package cn.go2china.android

import android.content.Context
import android.util.AtomicFile
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal enum class Appearance { System, Light, Dark }
internal val LocalDisplay = staticCompositionLocalOf<DisplayPreferences> { error("Display settings missing") }

internal class DisplayPreferences(private val context: Context) {
    private val prefs = context.getSharedPreferences("display", Context.MODE_PRIVATE)
    var language by mutableStateOf(
        cn.go2china.android.i18n.G2CLocale.normalize(
            prefs.getString("language", null) ?: Locale.getDefault().language,
        ).code,
    )
        private set
    var appearance by mutableStateOf(Appearance.entries.firstOrNull {
        it.name == prefs.getString("appearance", null)
    } ?: Appearance.System)
        private set

    fun toggleLanguage() {
        selectLanguage(if (language == "zh") "en" else "zh")
    }

    fun selectLanguage(code: String) {
        language = cn.go2china.android.i18n.G2CLocale.normalize(code).code
        prefs.edit().putString("language", language).apply()
    }

    fun select(value: Appearance) {
        appearance = value
        prefs.edit().putString("appearance", value.name).apply()
    }

    // Only the HK app persists this choice. A demo toggle is local to its synthetic session.
    private fun choice(scope: String): AtomicFile {
        val key = MessageDigest.getInstance("SHA-256").digest(scope.encodeToByteArray()).joinToString("") { "%02x".format(it) }
        return AtomicFile(File(context.noBackupFilesDir, "ai-consent-v1-$key"))
    }

    suspend fun allowsAI(scope: String): Boolean = withContext(Dispatchers.IO) {
        val file = choice(scope)
        if (!file.baseFile.exists()) return@withContext false
        try {
            file.readFully().contentEquals(byteArrayOf(1))
        } catch (_: IOException) {
            false
        }
    }

    suspend fun saveAI(scope: String, on: Boolean) = withContext(Dispatchers.IO) {
        val file = choice(scope)
        val bytes = byteArrayOf(if (on) 1 else 0)
        val out = file.startWrite()
        try {
            out.write(bytes)
            file.finishWrite(out)
        } catch (error: IOException) {
            file.failWrite(out)
            throw error
        }
        if (!file.readFully().contentEquals(bytes)) throw IOException("Choice not verified")
    }
}

private val light = lightColorScheme(
    primary = Color(0xFF642966), onPrimary = Color.White, secondary = Color(0xFF705371),
    tertiary = Color(0xFF15624D), primaryContainer = Color(0xFFF4EBF7),
    onPrimaryContainer = Color(0xFF463549), secondaryContainer = Color(0xFFF1E6F2),
    background = Color.White, surface = Color.White, onBackground = Color(0xFF352637),
    onSurface = Color(0xFF352637), onSurfaceVariant = Color(0xFF726478),
    surfaceVariant = Color(0xFFF2EBF3), surfaceContainerLow = Color(0xFFFAF8FB),
    surfaceContainer = Color(0xFFF7F2F7), outline = Color(0xFF806C81), outlineVariant = Color(0xFFEBE5EC),
    error = Color(0xFFB32840),
)
private val dark = darkColorScheme(
    primary = Color(0xFFE6B8EF), onPrimary = Color(0xFF381639), secondary = Color(0xFFE1C2E3),
    tertiary = Color(0xFF91D8C5), primaryContainer = Color(0xFF49304C),
    onPrimaryContainer = Color(0xFFFFEDFF), secondaryContainer = Color(0xFF46354A),
    background = Color(0xFF1A1420), surface = Color(0xFF241B2A), onBackground = Color(0xFFF4EAF5),
    onSurface = Color(0xFFF4EAF5), onSurfaceVariant = Color(0xFFCDBDD2),
    surfaceVariant = Color(0xFF48374A), surfaceContainerLow = Color(0xFF2F2533),
    surfaceContainer = Color(0xFF372B3E), outlineVariant = Color(0xFF514256), error = Color(0xFFFF8998),
)
private fun style(size: Int, line: Int, weight: FontWeight = FontWeight.Normal) =
    TextStyle(fontSize = size.sp, lineHeight = line.sp, fontWeight = weight)
private val travelType = Typography(
    headlineLarge = style(30, 37, FontWeight.Bold),
    headlineMedium = style(26, 33, FontWeight.Bold),
    headlineSmall = style(23, 30, FontWeight.SemiBold),
    titleLarge = style(22, 28, FontWeight.SemiBold),
    titleMedium = style(17, 23, FontWeight.SemiBold),
    titleSmall = style(15, 20, FontWeight.SemiBold),
    bodyLarge = style(16, 23), bodyMedium = style(14, 20),
    labelLarge = style(14, 19, FontWeight.SemiBold),
)

@Composable
internal fun TravelTheme(preferences: DisplayPreferences, content: @Composable () -> Unit) {
    val night = when (preferences.appearance) {
        Appearance.System -> isSystemInDarkTheme()
        Appearance.Dark -> true
        Appearance.Light -> false
    }
    CompositionLocalProvider(LocalDisplay provides preferences) {
        MaterialTheme(colorScheme = if (night) dark else light, typography = travelType,
            shapes = Shapes(medium = RoundedCornerShape(16.dp), large = RoundedCornerShape(22.dp))) {
            CompositionLocalProvider(LocalContentColor provides MaterialTheme.colorScheme.onSurface, content = content)
        }
    }
}

@Composable
internal fun TravelCanvas() {
    val night = MaterialTheme.colorScheme.background == dark.background
    val baseColor = if (night) dark.background else Color(0xFFFFFCFC)
    // Cached static ambient glow (eliminates continuous 60/120fps full-screen radial gradient overdraw).
    Box(
        Modifier.fillMaxSize().drawWithCache {
            val radius = (size.width * .49f).coerceAtLeast(1f)
            val redCenter = Offset(size.width * .05f, size.height * .31f)
            val violetCenter = Offset(size.width * .95f, size.height * .68f)
            val redBrush = Brush.radialGradient(listOf(Color(0xFFE0505E).copy(alpha = .09f), Color.Transparent), redCenter, radius)
            val violetBrush = Brush.radialGradient(listOf(Color(0xFF9466D6).copy(alpha = .10f), Color.Transparent), violetCenter, radius)
            val aspectScaleY = (size.height * .45f / (size.width * .7f).coerceAtLeast(1f)).coerceAtLeast(0.5f)
            onDrawBehind {
                drawRect(baseColor)
                scale(1.05f, 1.05f * aspectScaleY, redCenter) {
                    drawCircle(redBrush, radius, redCenter)
                }
                scale(1.05f, 1.05f * aspectScaleY, violetCenter) {
                    drawCircle(violetBrush, radius, violetCenter)
                }
            }
        },
    )
}
