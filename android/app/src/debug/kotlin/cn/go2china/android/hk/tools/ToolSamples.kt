package cn.go2china.android.hk.tools

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Provided by hkProbe only. Examples populate inputs, never receipts, choices or permissions. */
internal class ToolExample(val label: String, val fields: Map<Field, String>)
internal interface ToolSamples {
    fun choices(tool: Tool, source: String?, zh: Boolean, essentials: Boolean): List<ToolExample>
    fun photo(tool: Tool, source: String?): Media
    fun extraPhotos(tool: Tool, source: String?, zh: Boolean): List<Pair<String, () -> Media>> = emptyList()
    fun shopLabel(): Media
    fun shopReference(): Media
}

internal val LocalToolSamples = staticCompositionLocalOf<ToolSamples?> { null }

@Composable
internal fun Toolkit.Examples(tool: Tool, source: String?, enabled: Boolean, choose: (ToolExample) -> Unit) {
    if (!nav.isProbe) return
    val examples = LocalToolSamples.current?.choices(tool, source, zh, path.lastOrNull()?.page == Page.Essentials) ?: return
    if (examples.isEmpty()) return
    Note(t("离线示例 · 选择后可修改", "Offline examples · Tap to fill, then edit"))
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (example in examples) OutlinedButton({ choose(example) }, enabled = enabled) { Text(example.label) }
    }
}

@Composable
internal fun Toolkit.DemoNotice() {
    if (nav.isProbe) Note(t("离线演示 · 仅为示例，未向服务商查询或下单。",
        "Offline demo · Sample only. No provider check or booking."))
}
