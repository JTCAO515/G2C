package cn.go2china.android.hk.me

import org.junit.Assert.*
import org.junit.Test
import java.time.Instant
import java.time.YearMonth

class ProfilePracticeTest {
    private val client = Authenticated()
    private val api = MeApi(client)
    private val empty = Profile(null,null,emptySet(),emptySet(),null,null,18)
    private val time = Instant.parse(TIME)
    private val older = NeedConsent("me-profile-text.1",time.minusSeconds(20))
    private val latest = NeedConsent(PRACTICE_CONSENT,time)
    private val initial = Profile("River","1992-04",setOf("food"),setOf("vegetarian"),null,
        time.minusSeconds(20),18,mapOf("vegetarian" to older))

    private inner class Samples(var row: Profile) : ProfilePractice {
        override val owner = client
        override val now = YearMonth.of(2026,12)
        override val names = listOf("River","Sky")
        override val months = listOf("1992-04","2008-11","2008-12","2009-01","2007-01")
        override val needs = setOf("vegetarian","with_children","other")
        override val otherOptions = listOf("Quiet room","Window seat")
        var writes = 0
        var onWrite: () -> Profile = { error("Unexpected write") }
        var consent: String? = null
        init {
            client.replyTo = { request ->
                assertEquals("GET",request.method)
                assertEquals("/v4/me/profile",request.path)
                reply(bytes("version" to "ME-PROFILE.1","preferred_name" to row.name,"birth_year_month" to row.birth,
                    "help_with" to row.help,"needs" to row.consents.map { (code,entry) ->
                        mapOf("code" to code,"consent_text_version" to entry.version,"consented_at" to entry.recordedAt.toString())
                    },"needs_other" to row.other,"updated_at" to row.updated?.toString(),"min_age" to row.minAge).decodeToString())
            }
        }
        override fun birth(shown: Profile,month: String?,preferredName: String?): Profile {
            writes++
            return onWrite()
        }
        override fun optional(shown: Profile, needs: Set<String>, other: String?, consentVersion: String?,
                              help: Set<String>?): Profile {
            consent = consentVersion
            writes++
            return onWrite()
        }
    }

    @Test fun strictUtcAgeAndRejectedSamplesNeverWrite() {
        val samples = Samples(empty)
        assertTrue(practiceAgeAllowed("2008-11",samples.now,18))
        assertFalse(practiceAgeAllowed("2008-12",samples.now,18))
        assertFalse(practiceAgeAllowed("2009-01",samples.now,18))
        assertFalse(practiceAgeAllowed("2008-11",samples.now,19))
        assertThrows(IllegalArgumentException::class.java) { practiceAgeAllowed("2027-01",samples.now,18) }
        for (month in listOf("2008-12","2009-01")) {
            issue(Issue.UNDER_AGE) { PracticeEdit.Birth(empty,month,"River").apply(api,samples) }
        }
        issue(Issue.INVALID) { PracticeEdit.Birth(empty,"1990-05").apply(api,samples) }
        issue(Issue.INVALID) { PracticeEdit.Birth(empty,null,"arbitrary").apply(api,samples) }
        issue(Issue.INVALID) { PracticeEdit.Needs(empty,setOf("other"),"free text",emptySet()).apply(api,samples) }
        issue(Issue.INVALID) { PracticeEdit.Needs(empty,setOf("allergy"),null,emptySet()).apply(api,samples) }
        issue(Issue.INVALID) { PracticeEdit.Needs(empty,setOf("vegetarian"),"Quiet room",emptySet()).apply(api,samples) }
        assertEquals(0,samples.writes)
        assertTrue(client.requests.isEmpty())
    }

    @Test fun noRestrictedProductionWritesEvenWhenAPracticeExists() {
        Samples(empty)
        issue(Issue.ISOLATED_ONLY) { api.profile(ProfileEdit.Birth(api,"1992-04")) }
        issue(Issue.ISOLATED_ONLY) { api.profile(ProfileEdit.Birth(api,null)) }
        issue(Issue.ISOLATED_ONLY) { api.profile(ProfileEdit.Needs(api,setOf("other"),"Quiet room",PRACTICE_CONSENT)) }
        issue(Issue.ISOLATED_ONLY) { api.profile(ProfileEdit.Needs(api,emptySet(),null,null)) }
        assertTrue(client.requests.isEmpty())
    }

    @Test fun verifiedBirthAndExplicitClearKeepOtherFields() {
        val samples = Samples(initial)
        val loaded = api.profile()
        val next = Profile("River","2008-11",initial.help,initial.needs,null,time,18,initial.consents)
        samples.onWrite = { next.also { samples.row = it } }
        val saved = PracticeEdit.Birth(loaded,"2008-11").apply(api,samples)
        assertEquals("2008-11",saved.birth)
        val clear = PracticeEdit.Birth(saved,null)
        assertTrue(clear.removesDetails)
        samples.onWrite = {
            Profile("River",null,initial.help,initial.needs,null,time.plusSeconds(1),18,initial.consents)
                .also { samples.row = it }
        }
        val cleared = clear.apply(api,samples)
        assertNull(cleared.birth)
        assertEquals(initial.consents,cleared.consents)
        assertEquals(initial.help,cleared.help)
        issue(Issue.STALE) { clear.apply(api,samples) }
        assertEquals(2,samples.writes)
    }

    @Test fun consentAppliesToAdditionsAndRewordingOnly() {
        val samples = Samples(initial)
        val selected = setOf("vegetarian","other")
        fun next(other: String,grant: NeedConsent) = Profile(initial.name,initial.birth,initial.help,selected,
            other,grant.recordedAt,18,mapOf("vegetarian" to older,"other" to grant))
        samples.onWrite = { next("Quiet room",latest).also { samples.row = it } }
        val added = PracticeEdit.Needs(initial,selected,"Quiet room",initial.help).apply(api,samples)
        assertEquals("me-profile-text.2",samples.consent)
        assertEquals(older,added.consents["vegetarian"])
        val reworded = NeedConsent(PRACTICE_CONSENT,time.plusSeconds(3))
        samples.onWrite = { next("Window seat",reworded).also { samples.row = it } }
        val changed = PracticeEdit.Needs(added,selected,"Window seat",initial.help).apply(api,samples)
        assertEquals(PRACTICE_CONSENT,samples.consent)
        assertEquals(reworded,changed.consents["other"])
        val remove = PracticeEdit.Needs(changed,initial.needs,null,initial.help)
        assertTrue(remove.removesDetails)
        samples.onWrite = { initial.also { samples.row = it } }
        val kept = remove.apply(api,samples)
        assertNull(samples.consent)
        assertNull(kept.other)
        assertEquals(mapOf("vegetarian" to older),kept.consents)
        samples.onWrite = {
            Profile(initial.name,initial.birth,initial.help,emptySet(),null,time.plusSeconds(5),18)
                .also { samples.row = it }
        }
        val clear = PracticeEdit.Needs(kept,emptySet(),null,initial.help).apply(api,samples)
        assertTrue(clear.needs.isEmpty() && clear.consents.isEmpty())
        assertNull(samples.consent)
    }

    @Test fun refusalWrongReceiptAndMissingReadbackAreNotSuccess() {
        val samples = Samples(empty)
        samples.onWrite = { throw MeFailure(Issue.UNAVAILABLE) }
        issue(Issue.UNAVAILABLE) { PracticeEdit.Birth(empty,"2007-01").apply(api,samples) }
        samples.onWrite = { throw MeFailure(Issue.CONSENT) }
        issue(Issue.CONSENT) { PracticeEdit.Needs(empty,initial.needs,null,emptySet()).apply(api,samples) }
        samples.onWrite = { initial }
        val edit = PracticeEdit.Birth(empty,"1992-04")
        issue(Issue.UNKNOWN) { edit.apply(api,samples) }
        issue(Issue.STALE) { edit.apply(api,samples) }
        samples.onWrite = {
            client.replyTo = { reply("{}",503) }
            Profile(null,"1992-04",emptySet(),emptySet(),null,time,18)
        }
        issue(Issue.UNKNOWN) { PracticeEdit.Birth(empty,"1992-04").apply(api,samples) }
        assertEquals(4,samples.writes)
    }

    @Test fun rejectChangedConsentAndStaleOrForeignSession() {
        val samples = Samples(empty)
        issue(Issue.SESSION) { PracticeEdit.Birth(empty,"1992-04").apply(MeApi(Authenticated()),samples) }
        issue(Issue.CONFLICT) { PracticeEdit.Birth(initial,null).apply(api,samples) }
        assertEquals(0,samples.writes)
        samples.onWrite = {
            Profile(null,null,emptySet(),initial.needs,null,time,18,initial.consents).also { samples.row = it }
        }
        issue(Issue.UNKNOWN) { PracticeEdit.Needs(empty,initial.needs,null,emptySet()).apply(api,samples) }
        samples.row = initial
        samples.onWrite = { client.active = false; empty }
        issue(Issue.SESSION) { PracticeEdit.Birth(initial,null).apply(api,samples) }
        assertTrue(client.requests.all { it.method == "GET" })
    }

    @Test fun postConfirmReadbackConflictReportsUnknownAndPreventsRetry() {
        val samples = Samples(empty)
        val committed = Profile("River", "2008-11", emptySet(), emptySet(), null, time, 18)
        val mutatedElsewhere = Profile("Sky", "2008-11", emptySet(), emptySet(), null, time.plusSeconds(1), 18)
        samples.onWrite = {
            samples.row = mutatedElsewhere
            committed
        }
        val edit = PracticeEdit.Birth(empty, "2008-11", "River")
        issue(Issue.UNKNOWN) { edit.apply(api, samples) }
        issue(Issue.STALE) { edit.apply(api, samples) }
        assertEquals(1, samples.writes)
    }

    @Test fun unknownWriteReceiptLocksPracticeEditAgainstDoubleSubmit() {
        val samples = Samples(empty)
        samples.onWrite = { throw MeFailure(Issue.UNKNOWN) }
        val edit = PracticeEdit.Needs(empty, setOf("vegetarian"), null, setOf("food"))
        issue(Issue.UNKNOWN) { edit.apply(api, samples) }
        issue(Issue.STALE) { edit.apply(api, samples) }
        assertEquals(1, samples.writes)
    }

    @Test fun sessionExpiryDuringReadbackReturnsSessionWithoutSuccess() {
        val samples = Samples(empty)
        val saved = Profile("River", "2008-11", emptySet(), emptySet(), null, time, 18)
        samples.onWrite = {
            samples.row = saved
            client.replyTo = {
                client.active = false
                reply(bytes("version" to "ME-PROFILE.1", "preferred_name" to "River",
                    "birth_year_month" to "2008-11", "help_with" to emptyList<String>(),
                    "needs" to emptyList<Any>(), "needs_other" to null,
                    "updated_at" to time.toString(), "min_age" to 18).decodeToString())
            }
            saved
        }
        issue(Issue.SESSION) { PracticeEdit.Birth(empty, "2008-11", "River").apply(api, samples) }
        assertEquals(1, samples.writes)
    }
}
