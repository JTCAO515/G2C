package cn.go2china.android.hk.lio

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
}
