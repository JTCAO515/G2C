package cn.go2china.android.hk.tools

import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate

class ShopComparisonTest {
    private val original = Any()
    private val reference = Any()
    private val required = listOf(ShopSpec.Brand, ShopSpec.Model, ShopSpec.Edition, ShopSpec.Capacity)
    private val pair = ShopComparison(original = original).replaceReference(original, reference)
    private fun complete(): ShopComparison<Any> = required.fold(pair) { comparison, key ->
        comparison.edit(key, key.name).mark(key, ShopMatch.Match)
    }

    @Test fun everyRequiredValueAndManualCheckIsNecessary() {
        assertEquals(ShopOutcome.Incomplete, pair.outcome)
        assertEquals(required, pair.missing)
        assertEquals(ShopOutcome.Candidate, complete().outcome)
        for (key in required) {
            val pending = complete().mark(key, ShopMatch.Unknown)
            assertEquals(ShopOutcome.Incomplete, pending.outcome)
            assertEquals(listOf(key), pending.missing)
            for (value in listOf("", " ", "\u200B", "\u202E", "\u200B\uFEFF\u0000 \t\n")) {
                val empty = complete().edit(key, value).mark(key, ShopMatch.Match)
                assertEquals(ShopOutcome.Incomplete, empty.outcome)
                assertEquals(listOf(key), empty.missing)
            }
            val revised = complete().edit(key, "other")
            assertNull(revised.matches[key])
            assertEquals(ShopOutcome.Incomplete, revised.outcome)
        }
    }

    @Test fun aSingleDifferenceIncludingAccessoriesTakesPrecedenceOverAnyMissingValue() {
        for (key in ShopSpec.entries) {
            val mismatch = complete().mark(key, ShopMatch.Different)
            assertEquals(ShopOutcome.Different, mismatch.outcome)
            assertEquals(listOf(key), mismatch.differing)
        }
        assertEquals(ShopOutcome.Different, pair.mark(ShopSpec.Accessories, ShopMatch.Different).outcome)
        assertEquals(ShopOutcome.Candidate, complete().mark(ShopSpec.Accessories, ShopMatch.Unknown).outcome)
    }

    @Test fun replacingOrRemovingReferenceRetiresChecksAndReferencePricesOnly() {
        val prior = complete().copy(quote = "128", referenceQuote = "108.50", source = "private", note = "store",
            terms = mapOf(ShopTerm.Warranty to ShopAnswer.No), returns = "old", delivery = LocalDate.of(2026, 12, 25))
        for (next in listOf(null, Any())) {
            val changed = prior.replaceReference(original, next)
            assertEquals(ShopOutcome.Incomplete, changed.outcome)
            assertNull(changed.difference)
            assertTrue(changed.matches.isEmpty())
            assertTrue(changed.source.isEmpty())
            assertTrue(changed.terms.isEmpty())
            assertTrue(changed.returns.isEmpty())
            assertNull(changed.delivery)
            assertTrue(changed.referenceQuote.isEmpty())
            assertEquals(prior.specs, changed.specs)
            assertEquals("128", changed.quote)
            assertEquals("store", changed.note)
        }
        val noReference = prior.replaceReference(original, null)
        assertTrue(noReference.mark(ShopSpec.Model, ShopMatch.Match).matches.isEmpty())
    }

    @Test fun changingTheOriginalClearsEverythingAndLateReferenceCannotReturn() {
        val prior = complete().copy(category = ShopCategory.Electronics, quote = "99.90", referenceQuote = "140",
            note = "notes", terms = mapOf(ShopTerm.Invoice to ShopAnswer.Yes), returns = "written agreement",
            source = "private", delivery = LocalDate.of(2026, 12, 25))
        val other = Any()
        val replaced = prior.replaceOriginal(other)
        assertEquals(ShopComparison(original = other), replaced)
        assertSame(replaced, replaced.replaceReference(original, reference))
        assertEquals(ShopComparison<Any>(), prior.replaceOriginal(null))
        assertEquals(ShopOutcome.Incomplete, replaced.outcome)
        assertFalse(replaced.paired)
        assertEquals(ShopOutcome.Incomplete, prior.replaceOriginal(original).outcome)
    }

    @Test fun validCnyAmountsAreComparedExactlyWithoutInferringSpecificationOrValue() {
        val priced = pair.copy(quote = "¥128", referenceQuote = "CNY 108.50")
        assertEquals("19.50", priced.difference!!.toPlainString())
        assertEquals(ShopOutcome.Incomplete, priced.outcome)
        assertEquals("-0.01", priced.copy(quote = "108.49元").difference!!.toPlainString())
        assertEquals(0, priced.copy(quote = "￥108.5").difference!!.signum())
        assertEquals("0.20", priced.copy(quote = "rmb 0.30", referenceQuote = "0.10").difference!!.toPlainString())
        for (bad in listOf("0", "0.00", "-3", "$10", "USD 100", "1.001", "1e3", "NaN", "12/斤", "38-48",
            "", "0".repeat(32) + "1", "98?", "98¥", "\u202e120")) {
            assertNull(priced.copy(quote = bad).difference)
            assertNull(priced.copy(referenceQuote = bad).difference)
        }
    }

    @Test fun inquiryDoesNotExposeReferenceTermsNotesOrImageContent() {
        val draft = pair.edit(ShopSpec.Brand, "  北\u202E  京 ").edit(ShopSpec.Model, "S8\nX")
            .copy(quote = "88.20", note = "secret note", source = "private shop", referenceQuote = "321",
                returns = "receipt details", terms = mapOf(ShopTerm.Tax to ShopAnswer.Yes))
        assertEquals("您好，我想确认：北 京 S8 X · 报价 ¥88.20", draft.inquiryLead("4006381333931"))
        assertEquals("您好，我想确认：条码 4006381333931", pair.inquiryLead("4006381333931"))
        assertEquals("您好，我想确认这件商品：", pair.inquiryLead(null))
        assertEquals(4, shopQuestions.size)
        assertTrue(shopQuestions.all { it.first.endsWith("？") })
        assertEquals("ShopComparison", draft.toString())
    }

    @Test fun liveInputIsBoundedWithoutBreakingUnicodeOrDroppingATrailingSpace() {
        assertEquals("La Mer ", shopText("La  Mer\u200B ", 64))
        assertEquals("HK edition ", shopText("HK\nedition ", 64))
        assertEquals("蓝🟦", shopText("蓝🟦色", 2))
        assertEquals(64, pair.edit(ShopSpec.Brand, "B".repeat(180)).specs.getValue(ShopSpec.Brand).length)
    }
}
