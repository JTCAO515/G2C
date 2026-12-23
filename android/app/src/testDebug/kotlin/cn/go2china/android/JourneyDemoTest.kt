package cn.go2china.android

import java.io.IOException
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class JourneyDemoTest {
    @get:Rule val folder = TemporaryFolder()
    private fun store() = LocalStore(folder.root, Language.EN)

    @Test fun recomputedReviewCancelExplicitCommitAndFreshRound() {
        val store = store()
        val original = store.open().account
        fun go(step: DemoStep) = store.exercise(step).demo!!
        val before = go(DemoStep.Open)
        assertEquals(2L, before.trip.revision.version)
        val offer = go(DemoStep.Preview)
        assertEquals("14:30", offer.review!!.change.after.time)
        assertEquals(before.trip, offer.trip)
        assertEquals(before, go(DemoStep.Open))
        assertTrue(go(DemoStep.Accept(offer.review, false)).expired)
        val confirmed = go(DemoStep.Accept(go(DemoStep.Preview).review!!, false))
        assertTrue(confirmed.verified)
        assertEquals(3L, confirmed.trip.revision.version)
        assertTrue(confirmed.trip.stops[3].text.contains("首都博物馆"))
        assertEquals(before.trip.stops[4], confirmed.trip.stops[4])
        assertEquals(confirmed, store().exercise(DemoStep.Open).demo)
        assertEquals(original, store.open().account)
        assertEquals(before, go(DemoStep.Restart(confirmed.id!!)))
    }

    @Test fun lostReplySurvivesRestartAndSwitchOnlyOriginalLookupCanResolve() {
        val first = store()
        val preview = first.exercise(DemoStep.Preview).demo!!
        val confirm = DemoStep.Accept(preview.review!!, true)
        val pending = first.exercise(confirm).demo!!
        assertFalse(pending.verified)
        val check = DemoStep.Check(pending.id!!)
        val second = store()
        assertEquals(pending, second.exercise(confirm).demo)
        assertEquals(pending, second.exercise(DemoStep.Check("wrong")).demo)
        second.switchTo(Owner.B, Language.ZH)
        assertNull(store().exercise(check).demo)
        assertNull(second.exercise(confirm).demo)
        second.switchTo(Owner.A, Language.EN)
        assertEquals(pending, second.exercise(DemoStep.Open).demo)
        val verified = second.exercise(check).demo!!
        assertEquals(pending.id, verified.id)
        assertTrue(verified.verified)
        assertEquals(verified, store().exercise(confirm).demo)
    }

    @Test fun interruptedBetweenJournalAndCommitNeverSendsAgain() {
        var attempts = 0
        val first = JourneyDemo(folder.root) { attempts++; throw IOException("interrupted") }
        val accept = DemoStep.Accept(first.run(DemoStep.Preview).review!!, false)
        assertThrows(IOException::class.java) { first.run(accept) }
        val restored = JourneyDemo(folder.root) { attempts++ }
        val pending = restored.run(DemoStep.Open)
        val check = DemoStep.Check(pending.id!!)
        assertEquals(pending, restored.run(accept))
        assertTrue(restored.run(check).missing)
        assertFalse(restored.run(check).verified)
        assertEquals(1, attempts)
        assertEquals(pending.id, restored.run(DemoStep.Preview).id)
    }
}
