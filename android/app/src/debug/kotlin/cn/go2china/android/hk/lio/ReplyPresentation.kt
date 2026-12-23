package cn.go2china.android.hk.lio

import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle

// The item starts with the user's question. Keep the whole reply and its actions if they
// fit, otherwise move only as far as the first line of Lio's answer.
internal fun replyScrollDelta(itemTop: Int, itemHeight: Int, viewportEnd: Int, answerStart: Int): Int {
    val overflow = itemTop + itemHeight - viewportEnd
    return minOf(overflow, itemTop + answerStart).coerceAtLeast(0)
}

// Presentation only. Interpret paired, single-line strong emphasis. There is no link,
// HTML or action parser, and the original string remains the source for entity offsets.
private val inline = Regex("""`[^`]*`|(?<![\\*])\*\*([^\s*\\`](?:[^*\\`\r\n]*[^\s*\\`])?)\*\*(?!\*)""")
private val bold = SpanStyle(fontWeight = FontWeight.Bold)

internal fun styledReply(source: String): AnnotatedString = buildAnnotatedString {
    var start = 0
    for (match in inline.findAll(source)) {
        val content = match.groups[1] ?: continue
        append(source, start, match.range.first)
        withStyle(bold) { append(content.value) }
        start = match.range.last + 1
    }
    append(source, start, source.length)
}

@Composable
internal fun replyText(source: String) = remember(source) { styledReply(source) }
