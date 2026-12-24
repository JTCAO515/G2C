package cn.go2china.android.hk.auth

import android.animation.ValueAnimator
import android.provider.Settings
import android.view.accessibility.AccessibilityManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import cn.go2china.android.R
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

internal data class AvatarFlightTarget(
    val centerXFraction: Float = 0.5f,
    val centerYPx: Float? = null,
    val sizeDp: Float = 40f,
)

private fun isReducedMotionEnabled(context: android.content.Context): Boolean {
    if (!ValueAnimator.areAnimatorsEnabled()) return true
    return try {
        Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
    } catch (_: SecurityException) {
        false
    }
}

// Parity with iOS LioWakeCeremonyView + LioSignInHandoff avatar flight.
// Reduced motion skips spatial flight and uses a safe fade-in directly to the greeting.
@Composable
internal fun WakeCeremony(
    sequence: WakeSequence,
    language: String,
    enableFlight: Boolean = true,
    flightTarget: AvatarFlightTarget = AvatarFlightTarget(),
    reducedMotionOverride: Boolean? = null,
    onExpired: (() -> Unit)? = null,
) {
    val lifecycle = (LocalActivity.current as ComponentActivity).lifecycle
    DisposableEffect(sequence, lifecycle) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_PAUSE, Lifecycle.Event.ON_STOP -> sequence.pause()
                Lifecycle.Event.ON_RESUME -> {
                    if (sequence.abortIfInactive()) onExpired?.invoke() else sequence.resume()
                }
                else -> Unit
            }
        }
        if (lifecycle.currentState != Lifecycle.State.RESUMED) sequence.pause()
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
            sequence.pause()
        }
    }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    val context = LocalContext.current
    val accessible = context.getSystemService(AccessibilityManager::class.java).isTouchExplorationEnabled
    val reduced = reducedMotionOverride ?: isReducedMotionEnabled(context)
    val turn = sequence.turn
    var blink by remember(turn) { mutableStateOf(false) }
    var smile by remember(turn) { mutableStateOf(false) }
    var offerSkip by remember(turn) { mutableStateOf(false) }
    val entrance = remember(sequence) { Animatable(if (turn.step == WakeStep.ARRIVING) 0f else 1f) }
    val flightProgress = remember(sequence) { Animatable(0f) }

    LaunchedEffect(turn) {
        if (sequence.abortIfInactive()) {
            onExpired?.invoke()
            return@LaunchedEffect
        }
        if (!turn.paused) when (turn.step) {
            WakeStep.ARRIVING -> {
                if (reduced) entrance.snapTo(1f) else entrance.animateTo(1f, tween(300))
                if (sequence.abortIfInactive()) {
                    onExpired?.invoke()
                    return@LaunchedEffect
                }
                sequence.advance(turn, reduced, withFlight = enableFlight)
            }
            WakeStep.DOT -> { delay(3000); offerSkip = true }
            WakeStep.BLINK -> {
                delay(500)
                repeat(2) {
                    blink = true
                    delay(120)
                    blink = false
                    delay(120)
                }
                smile = true
                delay(1300)
                if (sequence.abortIfInactive()) {
                    onExpired?.invoke()
                    return@LaunchedEffect
                }
                sequence.advance(turn, reduced, withFlight = enableFlight)
            }
            WakeStep.GREET -> {
                if (reduced) {
                    entrance.animateTo(1f, tween(180))
                    delay(900)
                } else {
                    delay(1400)
                }
                if (sequence.abortIfInactive()) {
                    onExpired?.invoke()
                    return@LaunchedEffect
                }
                sequence.advance(turn, reduced, withFlight = enableFlight)
            }
            WakeStep.FLIGHT -> {
                flightProgress.snapTo(0f)
                flightProgress.animateTo(1f, tween(durationMillis = 520, easing = LinearEasing))
                if (sequence.abortIfInactive()) {
                    onExpired?.invoke()
                    return@LaunchedEffect
                }
                sequence.advance(turn, reduced, withFlight = enableFlight)
            }
            WakeStep.DONE -> Unit
        }
    }

    if (turn.step == WakeStep.FLIGHT) {
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val density = LocalDensity.current
            val widthPx = with(density) { maxWidth.toPx() }
            val heightPx = with(density) { maxHeight.toPx() }
            val startSizePx = with(density) { 104.dp.toPx() }
            val targetSizePx = with(density) { flightTarget.sizeDp.dp.toPx() }
            val targetYPx = flightTarget.centerYPx ?: with(density) { 28.dp.toPx() }
            val geometry = AvatarFlightGeometry(
                startCenterX = widthPx / 2f,
                startCenterY = heightPx / 2f,
                startSizePx = startSizePx,
                targetCenterX = widthPx * flightTarget.centerXFraction.coerceIn(0f, 1f),
                targetCenterY = targetYPx,
                targetSizePx = targetSizePx,
            )
            val frame = geometry.sample(flightProgress.value, reducedMotion = reduced)
            val scale = (frame.sizePx / startSizePx).coerceAtLeast(0.1f)
            val greetingAlpha = (1f - frame.revealProgress * 1.4f).coerceIn(0f, 1f)
            Column(
                Modifier.align(Alignment.Center).graphicsLayer { alpha = greetingAlpha },
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Spacer(Modifier.height(116.dp))
                Text("Hi, I'm Lio.", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                Text("你好，我是 Lio", style = MaterialTheme.typography.titleLarge)
            }
            Image(
                painterResource(R.drawable.tf105_eyes_smile),
                contentDescription = null,
                modifier = Modifier
                    .size(104.dp)
                    .offset {
                        IntOffset(
                            (frame.centerX - startSizePx / 2f).roundToInt(),
                            (frame.centerY - startSizePx / 2f).roundToInt(),
                        )
                    }
                    .graphicsLayer {
                        scaleX = scale
                        scaleY = scale
                        alpha = frame.alpha
                    },
            )
        }
        return
    }

    val frame = when {
        smile -> R.drawable.tf105_eyes_smile
        turn.eyes.size == 1 || blink -> R.drawable.tf105_eyes_half
        turn.eyes.size == 2 -> R.drawable.tf105_eyes_open
        else -> R.drawable.tf105_eyes_closed
    }
    Column(Modifier.fillMaxSize().graphicsLayer { alpha = entrance.value }
        .verticalScroll(rememberScrollState()).padding(horizontal = 18.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        if (turn.step == WakeStep.GREET || turn.step == WakeStep.DONE) {
            Image(painterResource(R.drawable.tf105_eyes_smile), null, Modifier.size(104.dp))
            Text("Hi, I'm Lio.", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Text("你好，我是 Lio", style = MaterialTheme.typography.titleLarge)
        } else {
            val canDot = !turn.paused && turn.step == WakeStep.DOT
            val both = t("Wake Lio", "唤醒 Lio")
            Box(Modifier.size(200.dp).then(if (!accessible) Modifier else Modifier
                .semantics { contentDescription = both }
                .clickable(enabled = canDot, role = Role.Button) { sequence.dot(turn, null) })) {
                Image(painterResource(frame), null, Modifier.fillMaxSize())
                if (!accessible) for (eye in Eye.entries) {
                    val left = eye == Eye.LEFT
                    val label = if (left) t("Dot the left eye", "点左眼") else t("Dot the right eye", "点右眼")
                    if (eye !in turn.eyes) Box(Modifier.offset(if (left) 30.dp else 106.dp, 92.dp)
                        .size(64.dp).semantics { contentDescription = label }
                        .clickable(enabled = canDot, role = Role.Button) { sequence.dot(turn, eye) })
                }
            }
            Text("点睛，唤醒 Lio", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Text("Dot the eyes to wake the lion", textAlign = TextAlign.Center)
            Spacer(Modifier.height(8.dp))
            Text(t("In lion dance, a new lion wakes when its eyes are dotted.", "醒狮要点了眼睛才算醒。"),
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center)
            if (offerSkip && canDot) {
                TextButton(onClick = { sequence.skip(turn) }) { Text(t("Skip", "跳过")) }
            } else Spacer(Modifier.height(48.dp))
        }
    }
}
