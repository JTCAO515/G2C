package cn.go2china.android.hk.lio

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp

// The item starts with the user's question. Keep the whole reply and its actions if they
// fit, otherwise move only as far as the first line of Lio's answer.
internal fun replyScrollDelta(itemTop: Int, itemHeight: Int, viewportEnd: Int, answerStart: Int): Int {
    val overflow = itemTop + itemHeight - viewportEnd
    return minOf(overflow, itemTop + answerStart).coerceAtLeast(0)
}

// Legacy inline-only bold helper preserved for existing contract checks. There is no link,
// HTML or action parser, and the original string remains the source for entity offsets.
private val inline = Regex("""`[^`]*`|(?<![\\*])\*\*([^\s*\\`](?:[^*\\`\r\n]*[^\s*\\`])?)\*\*(?!\*)""")
private val bold = SpanStyle(fontWeight = FontWeight.Bold)
private val italic = SpanStyle(fontStyle = FontStyle.Italic)
private val boldItalic = SpanStyle(fontWeight = FontWeight.Bold, fontStyle = FontStyle.Italic)
private val inlineCode = SpanStyle(fontFamily = FontFamily.Monospace)
private val safeLinkText = SpanStyle(fontWeight = FontWeight.Medium, textDecoration = TextDecoration.Underline)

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

internal sealed interface MarkdownBlock {
    data class Heading(val level: Int, val content: AnnotatedString) : MarkdownBlock
    data class Paragraph(val content: AnnotatedString, val isSectionHeading: Boolean = false) : MarkdownBlock
    data class BulletListItem(val indent: Int, val content: AnnotatedString) : MarkdownBlock
    data class OrderedListItem(val indent: Int, val ordinal: Int, val content: AnnotatedString) : MarkdownBlock
    data class BlockQuote(val content: AnnotatedString) : MarkdownBlock
}

private val headingLine = Regex("""^ {0,3}(#{1,3})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$""")
private val quoteLine = Regex("""^ {0,3}>[ \t]?(.*)$""")
private val bulletLine = Regex("""^( {0,8})[-*+][ \t]+(.+)$""")
private val orderedLine = Regex("""^( {0,8})([0-9]{1,3})[.)][ \t]+(.+)$""")
private val dividerLine = Regex("""^ {0,3}(?:-[ \t]*){3,}$|^ {0,3}(?:\*[ \t]*){3,}$|^ {0,3}(?:_[ \t]*){3,}$""")
private val dayHeading = Regex("""^(?:Day [0-9]{1,2}|第[0-9一二三四五六七八九十]{1,3}天)[ \t]*[:：–—]""", RegexOption.IGNORE_CASE)
private val escapable = setOf('*', '`', '[', ']', '\\')
private const val MAX_INLINE_DEPTH = 8

/** Safe public HTTPS host validation; rejects javascript:, http:, userinfo, IPs, localhost, and spoofed schemes. */
internal fun isSafePublicHttpsUrl(raw: String): String? = verifiedPublicHttpsHost(raw)

private fun findLineEnd(text: String, from: Int): Int {
    val nl = text.indexOf('\n', from)
    return if (nl == -1) text.length else nl
}

private fun findCharInRange(text: String, target: Char, from: Int, end: Int): Int {
    var cursor = from
    while (cursor < end) {
        if (text[cursor] == target) return cursor
        cursor++
    }
    return -1
}

private fun lastValidMultiStarCloser(text: String, from: Int, end: Int, width: Int): Int {
    var last = -1
    var cursor = from
    while (cursor <= end - width) {
        if (text[cursor] == '\\' && cursor + 1 < end) {
            cursor += 2
            continue
        }
        var matches = true
        for (offset in 0 until width) {
            if (text[cursor + offset] != '*') {
                matches = false
                break
            }
        }
        if (matches && cursor > from && !text[cursor - 1].isWhitespace()) {
            last = cursor
        }
        cursor++
    }
    return last
}

private fun lastValidSingleStarCloser(text: String, from: Int, end: Int): Int {
    var last = -1
    var cursor = from
    while (cursor < end) {
        if (text[cursor] == '\\' && cursor + 1 < end) {
            cursor += 2
            continue
        }
        if (text[cursor] == '*') {
            val prevStar = cursor > 0 && text[cursor - 1] == '*'
            val nextStar = cursor + 1 < end && text[cursor + 1] == '*'
            if (!prevStar && !nextStar && cursor > from && !text[cursor - 1].isWhitespace()) {
                last = cursor
            }
        }
        cursor++
    }
    return last
}

private fun findClosing(text: String, from: Int, end: Int, delimiter: String): Int {
    if (from >= end || text[from].isWhitespace()) return -1
    var cursor = from
    while (cursor <= end - delimiter.length) {
        if (text[cursor] == '\\' && cursor + 1 < end) {
            cursor += 2
            continue
        }
        if (text.startsWith(delimiter, cursor)) {
            if (cursor > from && !text[cursor - 1].isWhitespace()) {
                return cursor
            }
        }
        cursor++
    }
    return -1
}

private fun findMatchingLinkEnd(text: String, openParenIndex: Int): Int {
    var depth = 1
    var cursor = openParenIndex + 1
    while (cursor < text.length) {
        when (text[cursor]) {
            '(' -> depth++
            ')' -> {
                depth--
                if (depth == 0) return cursor
            }
        }
        cursor++
    }
    return -1
}

private fun isWordAttachedOpener(text: String, markerEnd: Int): Boolean =
    markerEnd < text.length && !text[markerEnd].isWhitespace()

private fun isArithmeticStar(text: String, index: Int): Boolean {
    val beforeSpace = index == 0 || text[index - 1].isWhitespace()
    val afterSpace = index + 1 >= text.length || text[index + 1].isWhitespace()
    return beforeSpace && afterSpace
}

private fun isWordAttachedCloser(text: String, markerStart: Int): Boolean =
    markerStart > 0 && !text[markerStart - 1].isWhitespace()

/**
 * Deterministic linear scanner for safe inline Markdown:
 * paired `***bold+italic***`, `**bold**`, `*italic*`, `` `code` ``, backslash escapes,
 * and `[label](url)` rendered as non-launching safe text (never attaching a clickable LinkAnnotation).
 * Unclosed word-attached markers are dropped cleanly so bare syntax never leaks.
 */
internal fun parseInlineMarkdown(source: String): AnnotatedString =
    parseInlineMarkdownBounded(source.replace("\u0000", ""), depth = 0)

private fun parseInlineMarkdownBounded(clean: String, depth: Int): AnnotatedString {
    if (clean.isEmpty()) return AnnotatedString("")
    val canNest = depth < MAX_INLINE_DEPTH
    return buildAnnotatedString {
        var i = 0
        var lineEnd = 0
        var nextCloseBracket = -2
        var nextBacktick = -2
        var lastTripleCloser = -2
        var lastDoubleCloser = -2
        var lastSingleCloser = -2
        while (i < clean.length) {
            if (i >= lineEnd) {
                lineEnd = findLineEnd(clean, i)
                nextCloseBracket = -2
                nextBacktick = -2
                lastTripleCloser = -2
                lastDoubleCloser = -2
                lastSingleCloser = -2
            }
            val ch = clean[i]
            if (ch == '\\' && i + 1 < clean.length && clean[i + 1] in escapable) {
                append(clean[i + 1])
                i += 2
                continue
            }
            if (ch == '`') {
                if (nextBacktick == -2 || (nextBacktick != -1 && nextBacktick <= i)) {
                    nextBacktick = findCharInRange(clean, '`', i + 1, lineEnd)
                }
                val close = nextBacktick
                if (close > i + 1) {
                    withStyle(inlineCode) { append(clean, i + 1, close) }
                    i = close + 1
                    continue
                }
                if (close == i + 1) {
                    i += 2
                    continue
                }
                // Drop dangling unclosed backtick instead of leaking raw Markdown.
                i++
                continue
            }
            if (ch == '[') {
                if (nextCloseBracket == -2 || (nextCloseBracket != -1 && nextCloseBracket <= i)) {
                    nextCloseBracket = findCharInRange(clean, ']', i + 1, lineEnd)
                }
                val labelEnd = nextCloseBracket
                if (labelEnd > i + 1 && labelEnd + 1 < clean.length && clean[labelEnd + 1] == '(') {
                    val urlEnd = findMatchingLinkEnd(clean, labelEnd + 1)
                    val label = clean.substring(i + 1, labelEnd)
                    if (urlEnd > labelEnd + 2) {
                        val url = clean.substring(labelEnd + 2, urlEnd).trim()
                        val safeHost = isSafePublicHttpsUrl(url)
                        val renderedLabel = if (canNest) parseInlineMarkdownBounded(label, depth + 1) else AnnotatedString(label)
                        if (safeHost != null) {
                            val start = length
                            withStyle(safeLinkText) { append(renderedLabel) }
                            append(" (")
                            append(safeHost)
                            append(")")
                            // Informational annotation only — never an auto-launching LinkAnnotation.
                            addStringAnnotation(tag = "safe_https_host", annotation = safeHost, start = start, end = length)
                        } else {
                            // Untrusted/unverified scheme (http:, javascript:, g2c-place-*, userinfo): strip target completely.
                            append(renderedLabel)
                        }
                        i = urlEnd + 1
                        continue
                    } else if (urlEnd == -1) {
                        // Malformed unclosed link target: render readable label only and discard broken URL tail.
                        append(if (canNest) parseInlineMarkdownBounded(label, depth + 1) else AnnotatedString(label))
                        break
                    }
                }
            }
            if (ch == '*') {
                var run = 0
                while (i + run < clean.length && clean[i + run] == '*') run++
                if (run >= 3) {
                    if (!canNest) {
                        i += run
                        continue
                    }
                    if (lastTripleCloser == -2) {
                        lastTripleCloser = lastValidMultiStarCloser(clean, i, lineEnd, 3)
                    }
                    val close = if (lastTripleCloser > i + 3) findClosing(clean, i + 3, lineEnd, "***") else -1
                    if (close > i + 3) {
                        val inner = clean.substring(i + 3, close)
                        withStyle(boldItalic) { append(parseInlineMarkdownBounded(inner, depth + 1)) }
                        i = close + 3
                        continue
                    }
                    // Unclosed or empty triple-asterisk marker: drop cleanly.
                    i += run
                    continue
                }
                if (run == 2) {
                    if (!canNest) {
                        i += 2
                        continue
                    }
                    if (lastDoubleCloser == -2) {
                        lastDoubleCloser = lastValidMultiStarCloser(clean, i, lineEnd, 2)
                    }
                    val close = if (lastDoubleCloser > i + 2) findClosing(clean, i + 2, lineEnd, "**") else -1
                    if (close > i + 2) {
                        val inner = clean.substring(i + 2, close)
                        if (inner.isNotBlank()) {
                            withStyle(bold) { append(parseInlineMarkdownBounded(inner, depth + 1)) }
                        }
                        i = close + 2
                        continue
                    }
                    // Drop dangling unclosed `**` instead of leaking bare marker.
                    if (isWordAttachedOpener(clean, i + 2) || isWordAttachedCloser(clean, i) || close == i + 2) {
                        i += 2
                        continue
                    }
                    i += 2
                    continue
                }
                if (run == 1) {
                    if (isArithmeticStar(clean, i)) {
                        append('*')
                        i++
                        continue
                    }
                    if (!canNest) {
                        i++
                        continue
                    }
                    if (lastSingleCloser == -2) {
                        lastSingleCloser = lastValidSingleStarCloser(clean, i, lineEnd)
                    }
                    val close = if (lastSingleCloser > i + 1) findClosingSingleStar(clean, i + 1, lineEnd) else -1
                    if (close > i + 1) {
                        val inner = clean.substring(i + 1, close)
                        if (inner.isNotBlank()) {
                            withStyle(italic) { append(parseInlineMarkdownBounded(inner, depth + 1)) }
                        }
                        i = close + 1
                        continue
                    }
                    // Drop stray word-attached unclosed `*`.
                    i++
                    continue
                }
            }
            append(ch)
            i++
        }
    }
}

private fun findClosingSingleStar(text: String, from: Int, end: Int): Int {
    if (from >= end || text[from].isWhitespace()) return -1
    var cursor = from
    while (cursor < end) {
        if (text[cursor] == '\\' && cursor + 1 < end) {
            cursor += 2
            continue
        }
        if (text[cursor] == '*') {
            val prevStar = cursor > 0 && text[cursor - 1] == '*'
            val nextStar = cursor + 1 < end && text[cursor + 1] == '*'
            if (!prevStar && !nextStar && cursor > from && !text[cursor - 1].isWhitespace()) {
                return cursor
            }
        }
        cursor++
    }
    return -1
}

private fun isFullyBold(text: AnnotatedString): Boolean {
    if (text.isEmpty()) return false
    var covered = 0
    val boldRanges = text.spanStyles
        .filter { it.item.fontWeight == FontWeight.Bold && it.end > it.start }
        .sortedBy { it.start }
    if (boldRanges.isEmpty()) return false
    for (range in boldRanges) {
        if (range.start > covered) return false
        covered = maxOf(covered, range.end)
    }
    return covered >= text.length
}

/** Parses safe block-level and inline Markdown aligned with iOS LioReplyMarkdown.swift. */
internal fun parseReplyMarkdown(source: String): List<MarkdownBlock> {
    val normalized = source.replace("\u0000", "").replace("\r\n", "\n").replace('\r', '\n')
    if (normalized.isEmpty()) return emptyList()
    val lines = normalized.split('\n')
    val blocks = mutableListOf<MarkdownBlock>()
    val paragraphBuffer = mutableListOf<String>()
    val quoteBuffer = mutableListOf<String>()

    fun flushParagraph() {
        if (paragraphBuffer.isEmpty()) return
        val raw = paragraphBuffer.joinToString("\n").trim()
        paragraphBuffer.clear()
        if (raw.isEmpty()) return
        val content = parseInlineMarkdown(raw)
        if (content.text.isEmpty()) return
        val plain = content.text.trim()
        val sectionHeading = plain.length in 1..90 &&
            '\n' !in plain &&
            '•' !in plain &&
            (isFullyBold(content) || dayHeading.containsMatchIn(plain))
        blocks += MarkdownBlock.Paragraph(content, sectionHeading)
    }

    fun flushQuote() {
        if (quoteBuffer.isEmpty()) return
        val raw = quoteBuffer.joinToString("\n").trim()
        quoteBuffer.clear()
        if (raw.isEmpty()) return
        val content = parseInlineMarkdown(raw)
        if (content.text.isNotEmpty()) blocks += MarkdownBlock.BlockQuote(content)
    }

    for (line in lines) {
        if (line.isBlank()) {
            flushParagraph()
            flushQuote()
            continue
        }
        val quoteMatch = quoteLine.matchEntire(line)
        if (quoteMatch != null) {
            flushParagraph()
            quoteBuffer += quoteMatch.groupValues[1]
            continue
        }
        flushQuote()
        if (dividerLine.matches(line)) {
            flushParagraph()
            continue
        }
        val headingMatch = headingLine.matchEntire(line)
        if (headingMatch != null) {
            flushParagraph()
            val level = headingMatch.groupValues[1].length.coerceIn(1, 3)
            val content = parseInlineMarkdown(headingMatch.groupValues[2].trim())
            if (content.text.isNotEmpty()) blocks += MarkdownBlock.Heading(level, content)
            continue
        }
        val bulletMatch = bulletLine.matchEntire(line)
        if (bulletMatch != null) {
            flushParagraph()
            val indent = (bulletMatch.groupValues[1].length / 2).coerceIn(0, 4)
            val content = parseInlineMarkdown(bulletMatch.groupValues[2].trim())
            if (content.text.isNotEmpty()) blocks += MarkdownBlock.BulletListItem(indent, content)
            continue
        }
        val orderedMatch = orderedLine.matchEntire(line)
        if (orderedMatch != null) {
            flushParagraph()
            val indent = (orderedMatch.groupValues[1].length / 2).coerceIn(0, 4)
            val ordinal = orderedMatch.groupValues[2].toIntOrNull() ?: 1
            val content = parseInlineMarkdown(orderedMatch.groupValues[3].trim())
            if (content.text.isNotEmpty()) blocks += MarkdownBlock.OrderedListItem(indent, ordinal, content)
            continue
        }
        paragraphBuffer += line
    }
    flushParagraph()
    flushQuote()
    return blocks
}

/** Single-AnnotatedString projection (used for history previews and unit assertions). */
internal fun renderReplyMarkdown(source: String): AnnotatedString {
    val blocks = parseReplyMarkdown(source)
    if (blocks.isEmpty()) return AnnotatedString("")
    return buildAnnotatedString {
        blocks.forEachIndexed { index, block ->
            if (index > 0) {
                val prevList = blocks[index - 1] is MarkdownBlock.BulletListItem || blocks[index - 1] is MarkdownBlock.OrderedListItem
                val currList = block is MarkdownBlock.BulletListItem || block is MarkdownBlock.OrderedListItem
                append(if (prevList && currList) "\n" else "\n\n")
            }
            when (block) {
                is MarkdownBlock.Heading -> withStyle(bold) { append(block.content) }
                is MarkdownBlock.Paragraph -> {
                    if (block.isSectionHeading) withStyle(bold) { append(block.content) }
                    else append(block.content)
                }
                is MarkdownBlock.BulletListItem -> {
                    append("  ".repeat(block.indent))
                    append("• ")
                    append(block.content)
                }
                is MarkdownBlock.OrderedListItem -> {
                    append("  ".repeat(block.indent))
                    append("${block.ordinal}. ")
                    append(block.content)
                }
                is MarkdownBlock.BlockQuote -> {
                    append("│ ")
                    withStyle(italic) { append(block.content) }
                }
            }
        }
    }
}

@Composable
internal fun ReplyMarkdown(source: String, modifier: Modifier = Modifier) {
    val blocks = remember(source) { parseReplyMarkdown(source) }
    val palette = MaterialTheme.colorScheme
    if (blocks.isEmpty()) return
    Column(modifier = modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (block in blocks) {
            when (block) {
                is MarkdownBlock.Heading -> {
                    val style = when (block.level) {
                        1 -> MaterialTheme.typography.titleLarge
                        2 -> MaterialTheme.typography.titleMedium
                        else -> MaterialTheme.typography.titleSmall
                    }
                    Text(block.content, style = style, fontWeight = FontWeight.SemiBold)
                }
                is MarkdownBlock.Paragraph -> {
                    if (block.isSectionHeading) {
                        Text(block.content, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    } else {
                        Text(block.content, style = MaterialTheme.typography.bodyLarge)
                    }
                }
                is MarkdownBlock.BulletListItem -> {
                    Row(Modifier.fillMaxWidth().padding(start = (block.indent * 12).dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("•", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold,
                            color = palette.primary)
                        Text(block.content, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                    }
                }
                is MarkdownBlock.OrderedListItem -> {
                    Row(Modifier.fillMaxWidth().padding(start = (block.indent * 12).dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("${block.ordinal}.", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold,
                            color = palette.primary)
                        Text(block.content, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                    }
                }
                is MarkdownBlock.BlockQuote -> {
                    Row(Modifier.fillMaxWidth()
                        .background(palette.surfaceContainerLow, RoundedCornerShape(8.dp))
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Box(Modifier.width(3.dp).heightIn(min = 20.dp).background(palette.primary, RoundedCornerShape(2.dp)))
                        Text(block.content, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium,
                            color = palette.onSurfaceVariant)
                    }
                }
            }
        }
    }
}
