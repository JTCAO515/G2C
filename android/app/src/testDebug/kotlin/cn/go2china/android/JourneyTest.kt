package cn.go2china.android

import java.io.File
import java.io.IOException
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class JourneyTest {
    @get:Rule val folder = TemporaryFolder()
    private val en = Language.EN
    private val a = Owner.A
    private val b = Owner.B
    private val now = 1000L
    private val request = "Move tomorrow afternoon indoors and keep dinner"
    private fun store() = LocalStore(folder.root, en)
    private fun offer() = Account(a).ask(request, en, now)
    private fun Account.choose(mode: Scenario, accept: Boolean = true) =
        decide(journey!!.proposal!!, accept, mode, en, now + 10)

    @Test fun diffOnlyReplacesAfternoon() {
        assertEquals(listOf(1, 1, 2, 2, 2, 3), Beijing.stops.map { it.day })
        assertEquals("北海公园", Beijing.afternoon.label(Language.ZH, false))
        assertEquals("Capital Museum", Beijing.afternoon.label(en, true))
        assertEquals("14:00", Beijing.afternoon.time)
        assertEquals(2, Beijing.afternoon.day)
        assertEquals("18:30", Beijing.dinner.time)
        assertEquals("烤鸭晚餐", Beijing.dinner.label(Language.ZH, true))
        assertEquals("北京市东城区金鱼胡同5-15号", Beijing.address)
    }

    @Test fun previewAndCancelNeverWriteTrip() {
        val pending = Account(a).ask("明天下午改成室内，晚餐别动", Language.ZH, now)
        assertEquals(Trip(), pending.journey!!.trip)
        val repeated = pending.ask("confirm", en, now)
        assertEquals(pending.journey, repeated.journey)
        val cancelled = repeated.choose(Scenario.LostReply, accept = false)
        assertEquals(Journey(), cancelled.journey)
        assertEquals(cancelled, cancelled.decide(pending.journey.proposal!!, true, Scenario.Normal, en, now))
    }

    @Test fun acceptOnceAndAskAboutLatest() {
        val before = offer()
        val accepted = before.choose(Scenario.Normal)
        assertEquals(Trip(2, true), accepted.journey!!.trip)
        assertEquals(accepted, accepted.decide(before.journey!!.proposal!!, true, Scenario.Normal, en, now))
        assertTrue(accepted.ask("Tomorrow?", en, now).turns.last().answer.contains("Capital Museum"))
        assertNull(accepted.ask(request, en, now).journey!!.proposal)
        assertEquals(Trip(3, false), accepted.ask("Back to Beihai", en, now).choose(Scenario.Normal).journey!!.trip)
    }

    @Test fun staleExpiredAndWrongReferenceAreRejected() {
        val pending = offer()
        val p = pending.journey!!.proposal!!
        val conflict = pending.choose(Scenario.Conflict)
        assertEquals(Trip(2, false, true), conflict.journey!!.trip)
        assertNull(conflict.journey.proposal)
        assertEquals(Journey(), pending.decide(p, true, Scenario.Normal, en, p.expires).journey)
        assertEquals(pending, pending.decide(p.copy(ref = "other"), true, Scenario.Normal, en, now))
        assertEquals(pending, pending.decide(p.copy(base = Trip(2)), true, Scenario.Normal, en, now))
    }

    @Test fun unknownSurvivesRestartOnlyOriginalReceiptCanResolveIt() {
        store().update(a) { offer().saveRoadbook(now).choose(Scenario.LostReply) }
        val frozen = store().open().account
        val j = frozen.journey!!
        val id = j.unknown!!
        assertEquals(1, j.trip.version)
        assertEquals(j, frozen.ask(request, en, now).journey)
        assertEquals(frozen, frozen.saveRoadbook(now + 30))
        assertEquals(frozen, frozen.checkAction("wrong", en, now))
        val missing = frozen.copy(journey = j.copy(receipt = null))
        assertEquals(missing, missing.checkAction(id, en, now))
        store().update(a) { it.checkAction(id, en, now + 40) }
        val resolved = store().open().account
        assertEquals(Journey(Trip(2, true), savedAt = now + 40), resolved.journey)
        assertEquals(resolved, resolved.checkAction(id, en, now + 50))
    }

    @Test fun switchHidesHistoryAddressTripAndPendingAndRejectsStaleCallbacks() {
        val first = store().update(a) { offer().saveRoadbook(now) }.account
        val ref = first.journey!!.proposal!!
        store().switchTo(b, Language.ZH)
        assertEquals(Session(Account(b), Language.ZH), store().open())
        assertEquals(Account(b), store().update(a) { error("stale edit") }.account)
        val empty = store().update(b) { it.decide(ref, true, Scenario.Normal, en, now).saveRoadbook(now) }.account
        assertEquals(Account(b), empty)
        val reply = store().update(b) { it.ask("hotel", en, now) }.account
        assertNull(reply.journey)
        assertFalse(reply.turns.last().answer.contains(Beijing.address))
        assertEquals(first, store().switchTo(a, en).account)
        assertEquals(reply, store().switchTo(b, en).account)
    }

    @Test fun rejectsCopiedAccountAndTruncatedStorage() {
        store().update(a) { offer() }
        val original = File(folder.root, "sandbox-A")
        original.copyTo(File(folder.root, "sandbox-B"), overwrite = true)
        assertThrows(IOException::class.java) { store().switchTo(b, en) }
        original.writeBytes(byteArrayOf(1))
        assertThrows(IOException::class.java) { store().open() }
    }

    @Test fun missingAccountDoesNotRestoreSeedTripOrExposeOtherAccount() {
        store().update(a) { offer().choose(Scenario.Normal) }
        store().switchTo(b, en)
        assertTrue(File(folder.root, "sandbox-A").delete())
        assertThrows(IOException::class.java) { store().switchTo(a, en) }
        assertEquals(Account(b), store().open().account)
        assertTrue(File(folder.root, "sandbox-B").delete())
        assertThrows(IOException::class.java) { store().open() }
    }

    @Test fun savedTripFollowsVerifiedVersionsAndSurvivesRestart() {
        store().update(a) { offer().saveRoadbook(now) }
        val pending = store().open().account.journey!!
        assertEquals(Trip(), pending.trip)
        store().update(a) { it.decide(pending.proposal!!, true, Scenario.Normal, en, now + 100) }
        val restored = store().open().account
        assertEquals(Journey(Trip(2, true), savedAt = now + 100), restored.journey)
        assertTrue(restored.turns.last().answer.contains("v2"))
        val duplicate = store().update(a) { it.decide(pending.proposal!!, true, Scenario.Normal, en, now + 200) }
        assertEquals(restored, duplicate.account)
    }

    @Test fun invalidQuestionsAndEmptyTripCannotStartProposals() {
        for (input in listOf("", "  ", "室内".repeat(MAX_QUESTION))) {
            assertEquals(Account(a), Account(a).ask(input, en, now))
        }
        assertNull(Account(b).ask(request, en, now).journey)
        assertNull(Account(a).ask("What time is dinner?", en, now).journey!!.proposal)
    }
}
