package cn.go2china.android.hk.auth

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.*
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.YearMonth

class FirstUsePracticeTest {
    private class Client : HkClient {
        override val scope = "offline"
        var active = true
        override fun isCurrent() = active
        var row = Profile(null, null, emptySet(), emptySet(), null, null, 18)
        var unavailable = false
        var reads = 0

        override fun execute(request: HkRequest): HkResponse {
            assertEquals("GET", request.method)
            assertEquals("/v4/me/profile", request.path)
            assertTrue(active)
            reads++
            if (unavailable) throw IOException()
            val records = row.needs.map { code ->
                mapOf("code" to code, "consented_at" to "2026-12-01T00:00:00.000+00:00",
                    "consent_text_version" to PRACTICE_CONSENT)
            }
            val body = bytes("version" to "ME-PROFILE.1", "preferred_name" to row.name,
                "birth_year_month" to row.birth, "help_with" to row.help, "needs" to records,
                "needs_other" to row.other, "updated_at" to null, "min_age" to row.minAge)
            return HkResponse(200, body, mapOf("Content-Type" to "application/json",
                "X-Request-ID" to "00000000-0000-4000-8000-000000000001"))
        }
    }

    private val client = Client()
    private val api = MeApi(client)
    private val consent = mutableListOf<String?>()
    private var writes = 0
    private var publish = true
    private var reject = true
    private val practice = object : ProfilePractice {
        override val owner = client
        override val now = YearMonth.of(2026, 12)
        override val names = listOf("River", "Sky")
        override val months = listOf("2008-11", "2008-12", "2009-01", "2007-01")
        override val needs = setOf("vegetarian", "other")
        override val otherOptions = listOf("Quiet room", "Window seat")
        override fun birth(shown: Profile, month: String?, preferredName: String?): Profile {
            writes++
            if (reject && month in setOf("2008-12","2009-01")) throw MeFailure(Issue.UNDER_AGE)
            if (month == "2007-01") throw MeFailure(Issue.UNAVAILABLE)
            val saved = Profile(preferredName, month, shown.help, shown.needs, shown.other, null, shown.minAge)
            if (publish) owner.row = saved
            return saved
        }
        override fun optional(shown: Profile, needs: Set<String>, other: String?, consentVersion: String?,
                              help: Set<String>?): Profile {
            writes++
            consent.add(consentVersion)
            owner.row = Profile(shown.name, shown.birth, help ?: shown.help, needs, other, null, shown.minAge)
            return owner.row
        }
    }
    private val flow = FirstUsePractice(api, practice)
    private fun refused(issue: Issue, block: () -> Unit) {
        assertEquals(issue, assertThrows(MeFailure::class.java) { block() }.issue)
    }

    @Test fun birthdayMonthAndYoungerRejectBothFieldsThenPriorMonthPasses() {
        flow.read()
        for (month in listOf("2008-12", "2009-01")) {
            refused(Issue.UNDER_AGE) { flow.required("River", month) }
            val current = api.profile()
            assertNull(current.name)
            assertNull(current.birth)
            assertFalse(flow.checking)
        }
        refused(Issue.UNDER_AGE) { flow.optional(emptySet(), emptySet(), null) }
        val current = flow.required("Sky", "2008-11")
        assertEquals("Sky", current.name)
        assertEquals("2008-11", current.birth)
        assertEquals(3, writes)
        assertEquals(4, client.reads)
    }

    @Test fun unavailableLeavesNoPartialNameAndDoesNotRetry() {
        flow.read()
        refused(Issue.UNAVAILABLE) { flow.required("Sky", "2007-01") }
        assertFalse(flow.checking)
        assertNull(api.profile().name)
        assertEquals(1, writes)
    }

    @Test fun optionalSkipIsInertAndOnlyNewChoicesOrChangedWordsCarryConsent() {
        flow.read()
        flow.required("River", "2008-11")
        flow.optional(emptySet(), emptySet(), null)
        assertEquals(1, writes)
        flow.optional(setOf("food"), setOf("vegetarian", "other"), "Quiet room")
        flow.optional(emptySet(), setOf("other"), "Quiet room")
        flow.optional(emptySet(), setOf("other"), "Window seat")
        val current = flow.optional(emptySet(), emptySet(), null)
        assertEquals(listOf("me-profile-text.2", null, "me-profile-text.2", null), consent)
        assertTrue(current.needs.isEmpty())
        assertNull(current.other)
        assertTrue(current.help.isEmpty())
    }

    @Test fun receiptAloneCannotAdvanceOrBypassAgeBoundary() {
        flow.read()
        publish = false
        refused(Issue.CONFLICT) { flow.required("River", "2008-11") }
        reject = false
        refused(Issue.UNKNOWN) { flow.required("River", "2008-12") }
        assertTrue(flow.checking)
        refused(Issue.PENDING) { flow.required("River", "2008-11") }
        assertEquals(2, writes)
    }

    @Test fun lostReadBackOnlyAllowsCurrentOwnerRead() {
        flow.read()
        client.unavailable = true
        refused(Issue.UNAVAILABLE) { flow.required("River", "2008-11") }
        refused(Issue.PENDING) { flow.required("Sky", "2008-11") }
        client.unavailable = false
        assertEquals("River", flow.read().name)
        assertFalse(flow.checking)
        assertEquals(1, writes)
    }

    @Test fun sameScopeIsNotSameSessionAndNoArbitraryInputsAreAccepted() {
        refused(Issue.SESSION) { FirstUsePractice(MeApi(Client()), practice).read() }
        flow.read()
        assertThrows(IllegalArgumentException::class.java) { flow.required("not-a-choice", "2008-11") }
        assertThrows(IllegalArgumentException::class.java) { flow.required("Sky", "1999-02") }
        flow.required("Sky", "2008-11")
        assertThrows(IllegalArgumentException::class.java) { flow.optional(emptySet(), setOf("other"), "not-a-choice") }
        client.active = false
        refused(Issue.SESSION) { flow.optional(emptySet(), setOf("vegetarian"), null) }
        refused(Issue.SESSION) { flow.read() }
        assertEquals(1, writes)
    }
}
