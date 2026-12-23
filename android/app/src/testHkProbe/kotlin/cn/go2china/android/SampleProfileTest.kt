package cn.go2china.android

import cn.go2china.android.hk.auth.FirstUsePractice
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.me.*
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test

class SampleProfileTest {
    private val client = ProbeClient(ProbeMode.FirstUse, "tf105-offline-FirstUse")
    private val sample = client.practice!!
    private val api = MeApi(client)
    private fun expect(issue: Issue, action: () -> Unit) {
        assertEquals(issue, assertThrows(MeFailure::class.java) { action() }.issue)
    }

    @Test fun onlyLHasFixedChoicesAndNoClientGainsRestrictedProfileAccess() {
        assertFalse(api.isolated)
        for (mode in ProbeMode.entries - ProbeMode.FirstUse - ProbeMode.Receipt) {
            val other = ProbeClient(mode, client.scope)
            assertNull(other.practice)
            assertFalse(MeApi(other).isolated)
        }
        expect(Issue.ISOLATED_ONLY) { api.profile(ProfileEdit.Birth(api, "1992-04")) }
        expect(Issue.ISOLATED_ONLY) { api.profile(ProfileEdit.Needs(api, emptySet(), null, null)) }
        for (key in listOf("birth_year_month", "preferred_name", "help_with", "needs")) {
            assertEquals(400, client.execute(HkRequest("PUT", "/v4/me/profile",
                bytes("version" to "ME-PROFILE.1", key to null))).status)
        }
        assertNull(api.profile().updated)
    }

    @Test fun rejectTheWholeEditUntilTheMonthAfterTheBirthdayAndRecheckTheOriginalSnapshot() {
        val empty = api.profile()
        assertNull(empty.name)
        assertNull(empty.birth)
        expect(Issue.UNDER_AGE) { sample.birth(empty, "2008-12", "River") }
        expect(Issue.UNDER_AGE) { sample.birth(empty, "2009-01", "River") }
        expect(Issue.UNAVAILABLE) { sample.birth(empty, "2007-01", "River") }
        expect(Issue.INVALID) { sample.birth(empty, "1992-05", "Sky") }
        expect(Issue.INVALID) { sample.birth(empty, "1992-04", "Not a preset") }
        assertNull(api.profile().updated)
        val adult = sample.birth(empty, "2008-11", "River")
        assertEquals("River", api.profile().name)
        assertEquals("2008-11", api.profile().birth)
        assertEquals(adult.updated, sample.birth(adult, "2008-11").updated)
        expect(Issue.CONFLICT) { sample.birth(empty, "1992-04", "Sky") }
        val cleared = sample.birth(adult, null)
        assertNull(cleared.birth)
        assertEquals("River", cleared.name)
        client.close()
        assertThrows(cn.go2china.android.hk.core.HkSessionLost::class.java) { sample.read() }
        expect(Issue.SESSION) { sample.birth(cleared, "1992-04", "Sky") }
        val replacement = ProbeClient(ProbeMode.FirstUse, client.scope)
        assertNull(MeApi(replacement).profile().name)
        expect(Issue.CONFLICT) { replacement.practice!!.birth(cleared, "1992-04") }
    }

    @Test fun initialSetupAndMeReadBackOneAccountWithoutEnablingProtectedWrites() {
        val setup = FirstUsePractice(api, sample)
        val me = MeApi(client)
        assertNull(setup.read().name)
        expect(Issue.UNDER_AGE) { setup.required("River", "2008-12") }
        assertNull(me.profile().name)
        expect(Issue.UNAVAILABLE) { setup.required("Sky", "2007-01") }
        assertNull(me.profile().updated)
        setup.required("River", "2008-11")
        val accepted = setup.optional(setOf("food"), setOf("other"), "Quiet room")
        val read = me.profile()
        assertEquals(accepted.updated, read.updated)
        assertEquals("River", read.name)
        assertEquals("2008-11", read.birth)
        assertEquals(setOf("food"), read.help)
        assertEquals(setOf("other"), read.needs)
        assertEquals("Quiet room", read.other)
        assertFalse(me.isolated)
        val change = PracticeEdit.Needs(read, read.needs, "Window seat", read.help)
        val revised = change.apply(me, sample)
        assertNotEquals(read.consents["other"], revised.consents["other"])
        expect(Issue.STALE) { change.apply(me, sample) }
        val cleared = PracticeEdit.Needs(revised, emptySet(), null, emptySet()).apply(me, sample)
        PracticeEdit.Birth(cleared, null).apply(me, sample)
        expect(Issue.CONFLICT) { setup.optional(emptySet(), read.needs, read.other) }
        val latest = setup.read()
        assertNull(latest.other)
        assertNull(latest.birth)
        assertTrue(latest.consents.isEmpty())
    }

    @Test fun optionalChoicesRequireFreshConsentOnlyForAdditionsOrRewording() {
        fun stamps() = response(client.execute(HkRequest("GET", "/v4/me/profile")).body)
            .list("needs").associate { value ->
                val item = value.obj()
                assertEquals(PRACTICE_CONSENT, item.str("consent_text_version"))
                item.str("code") to item.str("consented_at")
            }
        val p = api.profile()
        val needs = setOf("other", "vegetarian")
        val help = setOf("plan_trip", "translate")
        expect(Issue.CONSENT) { sample.optional(p, needs, "Quiet room", null, help) }
        expect(Issue.CONSENT) { sample.optional(p, needs, null, "old") }
        expect(Issue.INVALID) { sample.optional(p, needs, "Not a preset", PRACTICE_CONSENT) }
        expect(Issue.INVALID) { sample.optional(p, setOf("unknown"), null, PRACTICE_CONSENT) }
        expect(Issue.INVALID) { sample.optional(p, needs, null, PRACTICE_CONSENT, setOf("unknown")) }
        assertTrue(api.profile().help.isEmpty())
        assertTrue(stamps().isEmpty())
        val first = sample.optional(p, needs, "Quiet room", PRACTICE_CONSENT, help)
        val initial = stamps()
        assertEquals(needs, initial.keys)
        expect(Issue.CONSENT) { sample.optional(first, needs, "Window seat", null) }
        assertEquals("Quiet room", api.profile().other)
        val changed = sample.optional(first, needs, "Window seat", PRACTICE_CONSENT)
        assertEquals(initial["vegetarian"], stamps()["vegetarian"])
        assertNotEquals(initial["other"], stamps()["other"])
        val kept = sample.optional(changed, setOf("vegetarian"), null, null)
        assertEquals(help, kept.help)
        assertNull(kept.other)
        assertEquals(mapOf("vegetarian" to initial["vegetarian"]), stamps())
        sample.optional(kept, emptySet(), null, null, emptySet())
        assertTrue(stamps().isEmpty())
        assertTrue(api.profile().help.isEmpty())
    }

    @Test fun postConfirmReadbackConflictFailsClosedWithoutBlindOverwrite() {
        val initial = api.profile()
        val conflicting = object : ProfilePractice by sample {
            override fun birth(shown: Profile, month: String?, preferredName: String?): Profile {
                val receipt = sample.birth(shown, month, preferredName)
                // Simulate another device modifying the row right before the read-back step.
                sample.birth(receipt, "1992-04", "Sky")
                return receipt
            }
        }
        val flow = FirstUsePractice(api, conflicting)
        flow.read()
        expect(Issue.CONFLICT) { flow.required("River", "2008-11") }
        assertEquals("Sky", api.profile().name)
        assertEquals("1992-04", api.profile().birth)
        expect(Issue.CONFLICT) { sample.birth(initial, "2008-11", "River") }
    }

    @Test fun sessionExpiryBeforeReadbackInvalidatesFirstUseSnapshot() {
        val expiring = object : ProfilePractice by sample {
            override fun birth(shown: Profile, month: String?, preferredName: String?): Profile {
                val saved = sample.birth(shown, month, preferredName)
                client.close()
                return saved
            }
        }
        val flow = FirstUsePractice(api, expiring)
        flow.read()
        expect(Issue.SESSION) { flow.required("River", "2008-11") }
        expect(Issue.SESSION) { flow.read() }
    }
}
