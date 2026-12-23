package cn.go2china.android.hk.lio

import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import cn.go2china.android.journey.field
import cn.go2china.android.journey.obj
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import org.junit.Assert.*
import org.junit.Test

class ReplyPresentationTest {
    @Test fun longRepliesStopAtTheAnswerAndShortRepliesKeepTheirControls() {
        // Tall itinerary under the answer, then a reply that fits after clipping part of the question.
        assertEquals(84, replyScrollDelta(itemTop = 0, itemHeight = 840, viewportEnd = 303, answerStart = 84))
        assertEquals(17, replyScrollDelta(0, 320, 303, 84))
        assertEquals(0, replyScrollDelta(60, 243, 303, 84))
        assertEquals(0, replyScrollDelta(0, 320, 600, 84))
        assertEquals(156, replyScrollDelta(0, 1012, 303, 156))
    }

    @Test fun richAnswerPreservesWireOffsetsWhileDisplayingBoldText() {
        val example = response(requireNotNull(javaClass.getResourceAsStream("/hk/lio/answer-cards.json"))
            .use { it.readBytes() }).field("5").obj()
        val raw = example.text("answer")
        val original = raw.toByteArray()
        val display = styledReply(raw)
        assertTrue(display.text.startsWith("上午去故宫，"))
        val emphasis = display.spanStyles.single()
        assertEquals(FontWeight.Bold, emphasis.item.fontWeight)
        assertEquals("故宫", display.text.substring(emphasis.start, emphasis.end))
        assertArrayEquals(original, raw.toByteArray())
        assertEquals(listOf("故宫", "景山公园", "王府井"),
            decodeEvidence(example.field("rich").obj(), raw).places.map { it.name })
    }

    @Test fun severalSpansAndUnicodeAreKeptInOrder() {
        val reply = styledReply("😀 **你好**\n\nSee **the Palace Museum**.")
        assertEquals("😀 你好\n\nSee the Palace Museum.", reply.text)
        assertEquals(listOf("你好", "the Palace Museum"),
            reply.spanStyles.map { reply.text.substring(it.start, it.end) })
    }

    @Test fun incompleteMarkersCodeAndLinksStayInert() {
        for (raw in listOf("", "2 * 3", "**未完成", "***nested***", "** **", "**a\nb**",
            "\\**escaped**", "`**code**`", "[故宫](g2c-place-abc:pl_bj_gugong)",
            "[example](https://example.org/)", "<b>plain</b>", "__unknown__")) {
            val reply = styledReply(raw)
            assertEquals(raw, reply.text)
            assertTrue(reply.spanStyles.isEmpty())
            assertTrue(reply.getLinkAnnotations(0, reply.length).isEmpty())
        }
        val mixed = styledReply("**故宫** [other](g2c-place-test:anything)")
        assertEquals("故宫 [other](g2c-place-test:anything)", mixed.text)
        assertTrue(mixed.getLinkAnnotations(0, mixed.length).isEmpty())
    }

    @Test fun fullMarkdownSupportsBlocksInlineAndSafeLinkTextWithoutAutoLaunch() {
        val source = """
            # 北京攻略

            ## 上午安排
            ### 核心景点
            - **故宫** [官网](https://www.dpm.org.cn/)
              - *景山公园* 俯瞰全景
            1. 使用 `GET /v4/lio/timeline` 核对
            2. 跳过 [坏链接](javascript:alert(1)) 与 [伪造](g2c-place-fake:pl_bj_gugong)

            > 请以当日官方公告为准。

            第1天：中轴线漫步
        """.trimIndent()
        val blocks = parseReplyMarkdown(source)
        assertEquals(1, (blocks[0] as MarkdownBlock.Heading).level)
        assertEquals(2, (blocks[1] as MarkdownBlock.Heading).level)
        assertEquals(3, (blocks[2] as MarkdownBlock.Heading).level)
        val firstBullet = blocks[3] as MarkdownBlock.BulletListItem
        assertEquals(0, firstBullet.indent)
        assertTrue(firstBullet.content.text.contains("www.dpm.org.cn"))
        assertTrue(firstBullet.content.spanStyles.any { it.item.fontWeight == FontWeight.Bold })
        val nestedBullet = blocks[4] as MarkdownBlock.BulletListItem
        assertEquals(1, nestedBullet.indent)
        assertTrue(nestedBullet.content.spanStyles.any { it.item.fontStyle == FontStyle.Italic })
        val ordered1 = blocks[5] as MarkdownBlock.OrderedListItem
        assertEquals(1, ordered1.ordinal)
        assertTrue(ordered1.content.spanStyles.any { it.item.fontFamily == FontFamily.Monospace })
        val ordered2 = blocks[6] as MarkdownBlock.OrderedListItem
        assertFalse(ordered2.content.text.contains("javascript"))
        assertFalse(ordered2.content.text.contains("g2c-place"))
        assertTrue(blocks[7] is MarkdownBlock.BlockQuote)
        assertTrue((blocks[8] as MarkdownBlock.Paragraph).isSectionHeading)

        val rendered = renderReplyMarkdown(source)
        assertTrue(rendered.getLinkAnnotations(0, rendered.length).isEmpty())
        assertFalse(rendered.text.contains("javascript:"))
        assertFalse(rendered.text.contains("g2c-place-fake"))
        assertTrue(rendered.text.contains("故宫"))
        assertTrue(rendered.text.contains("│ 请以当日官方公告为准。"))
    }

    @Test fun fullMarkdownDropsUnclosedMarkersAndHandlesHostileInputsSafely() {
        val unclosedBold = parseInlineMarkdown("注意 **未闭合内容")
        assertFalse(unclosedBold.text.contains("**"))
        assertEquals("注意 未闭合内容", unclosedBold.text)

        val unclosedItalic = parseInlineMarkdown("查看 *景山公园")
        assertFalse(unclosedItalic.text.contains("*"))
        assertEquals("查看 景山公园", unclosedItalic.text)

        val unclosedCode = parseInlineMarkdown("示例 `code")
        assertFalse(unclosedCode.text.contains("`"))
        assertEquals("示例 code", unclosedCode.text)

        val arithmetic = parseInlineMarkdown("步行 2 * 3 分钟")
        assertEquals("步行 2 * 3 分钟", arithmetic.text)

        val escaped = parseInlineMarkdown("""\*literal\* and \`tick\`""")
        assertEquals("*literal* and `tick`", escaped.text)

        val triple = parseInlineMarkdown("***重点***")
        assertEquals("重点", triple.text)
        assertTrue(triple.spanStyles.any { it.item.fontWeight == FontWeight.Bold && it.item.fontStyle == FontStyle.Italic })

        val badLink = parseInlineMarkdown("[官网](https://user:pass@example.org/) [http](http://example.org/) [broken](https://example.org")
        assertFalse(badLink.text.contains("user:pass"))
        assertFalse(badLink.text.contains("http://"))
        assertTrue(badLink.getLinkAnnotations(0, badLink.length).isEmpty())

        val html = parseInlineMarkdown("<script>alert(1)</script>")
        assertEquals("<script>alert(1)</script>", html.text)

        val hostile = parseReplyMarkdown("\u0000😀 **a\r\n***\r\n> \u0000quote")
        assertFalse(hostile.any { it.toString().contains("\u0000") })
    }

    @Test fun markdownLinksWithNestedParenthesesStripSafelyWithoutStrayClosingParen() {
        val jsLink = parseInlineMarkdown("避免点击[未核实链接](javascript:alert(1))或[伪造地点](g2c-place-fake:pl_bj_gugong)")
        assertEquals("避免点击未核实链接或伪造地点", jsLink.text)
        assertFalse(jsLink.text.contains(")"))
        assertFalse(jsLink.text.contains("javascript"))
        assertFalse(jsLink.text.contains("alert"))
        assertTrue(jsLink.getLinkAnnotations(0, jsLink.length).isEmpty())

        val nestedSafe = parseInlineMarkdown("[百科](https://en.wikipedia.org/wiki/Forbidden_City_(Beijing))")
        assertEquals("百科 (en.wikipedia.org)", nestedSafe.text)
        assertTrue(nestedSafe.getLinkAnnotations(0, nestedSafe.length).isEmpty())

        val unclosedOuter = parseInlineMarkdown("[坏](javascript:alert(1)")
        assertEquals("坏", unclosedOuter.text)
        assertFalse(unclosedOuter.text.contains("javascript"))
    }

    @Test fun inlineMarkdownBoundsNestingDepthAndHandlesLargeMalformedInputsLinearly() {
        val deepNested = "**".repeat(50) + "核心" + "**".repeat(50)
        val deepOut = parseInlineMarkdown(deepNested)
        assertTrue(deepOut.text.contains("核心"))
        assertTrue(deepOut.getLinkAnnotations(0, deepOut.length).isEmpty())

        val deepUnsafeLink = "**".repeat(20) + "[坏](javascript:alert(1))" + "**".repeat(20)
        val deepUnsafeOut = parseInlineMarkdown(deepUnsafeLink)
        assertFalse(deepUnsafeOut.text.contains("javascript"))
        assertFalse(deepUnsafeOut.text.contains("alert"))
        assertTrue(deepUnsafeOut.getLinkAnnotations(0, deepUnsafeOut.length).isEmpty())

        val payloads = listOf(
            "**a ".repeat(4000),
            "[".repeat(4000) + "]",
            "*x ".repeat(4000),
            "`x ".repeat(4000),
            "[a](https://example.org/".repeat(200),
            "**a ".repeat(3000) + "z**",
            "[".repeat(3000) + "a](javascript:alert(1)",
        )
        val startNanos = System.nanoTime()
        for (payload in payloads) {
            val parsed = parseInlineMarkdown(payload)
            assertTrue(parsed.getLinkAnnotations(0, parsed.length).isEmpty())
            assertFalse(parsed.text.contains("javascript:"))
        }
        val elapsedMs = (System.nanoTime() - startNanos) / 1_000_000L
        assertTrue("Expected linear inline markdown scan (<500ms), took ${elapsedMs}ms", elapsedMs < 500L)
    }
}
