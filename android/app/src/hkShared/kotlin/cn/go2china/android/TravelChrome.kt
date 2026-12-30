package cn.go2china.android

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation

internal val tabs = listOf(AppDestination.Trips, AppDestination.Toolkit, AppDestination.Me, AppDestination.Lio)
internal fun Boolean.copy(zh: String, en: String) = if (this) zh else en

@Composable
private fun Modifier.pill(): Modifier {
    val colors = MaterialTheme.colorScheme
    return shadow(7.dp, CircleShape, ambientColor = Color(0x295B3F66), spotColor = Color(0x375B3F66))
        .background(colors.surfaceContainer.copy(alpha = .95f), CircleShape)
        .border(1.dp, colors.surface.copy(alpha = .85f), CircleShape)
}

@Composable
internal fun DemoLabel(label: String, modifier: Modifier = Modifier) {
    Text(label, modifier.padding(vertical = 1.dp).background(MaterialTheme.colorScheme.primaryContainer,
        CircleShape).padding(horizontal = 10.dp, vertical = 2.dp), color = MaterialTheme.colorScheme.primary,
        style = MaterialTheme.typography.labelSmall)
}

@Composable
internal fun HomeHeader(
    zh: Boolean,
    probe: String?,
    signedIn: Boolean,
    language: () -> Unit,
    languageCode: String = if (zh) "zh" else "en",
) {
    val nav = LocalAppNavigation.current
    val locale = G2CLocale.normalize(languageCode)
    val langChip = if (locale == G2CLocale.ZH) "中文" else locale.code.uppercase()
    val langDesc = G2CCopy.settingsLanguageLabel(locale)
    Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
        if (signedIn) {
            IconButton(onClick = { nav.open(AppDestination.Settings) }, modifier = Modifier.size(48.dp).pill()) {
                Icon(Icons.Default.Settings, G2CCopy.settingsTitle(locale), Modifier.size(21.dp))
            }
        } else {
            TextButton(
                onClick = language,
                modifier = Modifier.heightIn(min = 48.dp).semantics { contentDescription = langDesc },
            ) { Text(langChip) }
        }
        if (signedIn) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (probe != null) DemoLabel(probe)
                TextButton(
                    onClick = language,
                    modifier = Modifier.heightIn(min = 48.dp).semantics { contentDescription = langDesc },
                ) { Text(langChip) }
            }
        } else if (probe != null) DemoLabel(probe)
        Box(Modifier.size(48.dp).pill().clickable(role = Role.Button, onClickLabel = G2CCopy.localSupportTitle(locale)) {
            nav.open(AppDestination.Help)
        }.semantics { contentDescription = "SOS · ${G2CCopy.localSupportTitle(locale)}" }, contentAlignment = Alignment.Center) {
            Text("SOS", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Bold, fontSize = 14.sp)
        }
    }
}

@Composable
internal fun PageHeader(
    page: AppDestination,
    zh: Boolean,
    probe: String?,
    back: () -> Unit,
    languageCode: String = if (zh) "zh" else "en",
) {
    val locale = G2CLocale.normalize(languageCode)
    Row(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = back, modifier = Modifier.size(48.dp)) {
            Icon(Icons.AutoMirrored.Filled.ArrowBack, G2CCopy.backButton(locale))
        }
        Text(when (page) {
            AppDestination.Settings -> G2CCopy.settingsTitle(locale)
            AppDestination.Account -> if (probe == null) G2CCopy.accountTitle(locale) else G2CCopy.switchScenesTitle(locale)
            else -> G2CCopy.localSupportTitle(locale)
        }, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        if (probe != null) DemoLabel(probe)
        if (page == AppDestination.Account) {
            val nav = LocalAppNavigation.current
            TextButton(
                onClick = { nav.open(AppDestination.Help) },
                modifier = Modifier.heightIn(min = 48.dp).semantics { contentDescription = "SOS · ${G2CCopy.localSupportTitle(locale)}" },
            ) {
                Text("SOS", color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
internal fun FloatingTabs(
    active: AppDestination,
    zh: Boolean,
    select: (AppDestination) -> Unit,
    languageCode: String = if (zh) "zh" else "en",
) {
    val width = LocalConfiguration.current.screenWidthDp
    val locale = G2CLocale.normalize(languageCode)
    Row(Modifier.widthIn(max = 560.dp).fillMaxWidth()
        .padding(horizontal = if (width < 360) 14.dp else 27.dp, vertical = 9.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.weight(1f).pill().padding(horizontal = 4.dp, vertical = 3.dp)) {
            for (page in tabs.dropLast(1)) {
                FloatingItem(page, active == page, locale, Modifier.weight(1f)) { select(page) }
            }
        }
        Box(Modifier.width(64.dp).pill().padding(3.dp)) {
            FloatingItem(AppDestination.Lio, active == AppDestination.Lio, locale, Modifier.fillMaxWidth()) {
                select(AppDestination.Lio)
            }
        }
    }
}

@Composable
private fun FloatingItem(page: AppDestination, selected: Boolean, locale: G2CLocale, modifier: Modifier, click: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val ink = if (selected) colors.primary else colors.onSurfaceVariant
    val label = when (page) {
        AppDestination.Trips -> G2CCopy.tabTrips(locale)
        AppDestination.Toolkit -> G2CCopy.tabToolkit(locale)
        AppDestination.Me -> G2CCopy.tabMe(locale)
        else -> "Lio"
    }
    Column(modifier.heightIn(min = 48.dp).clip(CircleShape)
        .background(if (selected) colors.surface else Color.Transparent)
        .selectable(selected, role = Role.Tab, onClick = click), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center) {
        if (page == AppDestination.Lio) {
            Image(painterResource(R.drawable.tf105_lio_head), null, Modifier.size(27.dp))
        } else {
            Canvas(Modifier.size(22.dp)) {
                val pen = Stroke(if (selected) 2.1f else 1.7f, cap = StrokeCap.Round)
                scale(size.width / 24f, pivot = Offset.Zero) {
                    when (page) {
                        AppDestination.Trips -> {
                            drawRoundRect(ink, Offset(3f, 5f), Size(18f, 16f), CornerRadius(4f), pen)
                            drawLine(ink, Offset(3f, 10f), Offset(21f, 10f), pen.width)
                            for (x in listOf(8f, 16f)) drawLine(ink, Offset(x, 3f), Offset(x, 7f), pen.width, StrokeCap.Round)
                            for (x in listOf(8f, 12f, 16f)) drawCircle(ink, 1.1f, Offset(x, 15f))
                        }
                        AppDestination.Toolkit -> for (x in listOf(3f, 14f)) for (y in listOf(3f, 14f)) {
                            drawRoundRect(ink, Offset(x, y), Size(7f, 7f), CornerRadius(2.3f), pen)
                        }
                        else -> {
                            drawCircle(ink, 9.5f, Offset(12f, 12f), style = pen)
                            drawCircle(ink, 3f, Offset(12f, 9f), style = pen)
                            drawArc(ink, 196f, 148f, false, Offset(5.5f, 15f), Size(13f, 10f), style = pen)
                        }
                    }
                }
            }
        }
        Text(label, color = ink, fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
            fontSize = 11.sp, lineHeight = 14.sp)
        if (page != AppDestination.Lio) {
            Spacer(Modifier.padding(top = 2.dp).size(16.dp, 2.dp)
                .background(if (selected) ink else Color.Transparent, RoundedCornerShape(2.dp)))
        }
    }
}
