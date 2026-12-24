package cn.go2china.android.hk.me

// One reviewed change against one synthetic snapshot. Only the injected offline host
// implements writes. The ordinary profile API is used for reads, never as a write fallback.
internal sealed class PracticeEdit(val shown: Profile) {
    class Birth(shown: Profile,val month: String?,val name: String? = null) : PracticeEdit(shown)
    class Needs(shown: Profile,values: Set<String>,val other: String?,help: Set<String>) : PracticeEdit(shown) {
        val values = values.toSet()
        val help = help.toSet()
        val additions = (values - shown.needs) + if (other != null && other != shown.other) setOf("other") else emptySet()
        val consentVersion = if (additions.isEmpty()) null else PRACTICE_CONSENT
    }

    val removesDetails: Boolean get() = when (this) {
        is Birth -> month == null && shown.birth != null
        is Needs -> !values.containsAll(shown.needs) || (other == null && shown.other != null) ||
            !help.containsAll(shown.help)
    }
    private var submitted = false

    private fun matches(p: Profile): Boolean = p.minAge == shown.minAge && when (this) {
        is Birth -> p.name == (name ?: shown.name) && p.birth == month && p.needs == shown.needs &&
            p.other == shown.other && p.help == shown.help
        is Needs -> p.name == shown.name && p.birth == shown.birth && p.needs == values &&
            p.other == other && p.help == help
    }

    @Synchronized
    fun apply(api: MeApi,practice: ProfilePractice): Profile {
        if (submitted) throw MeFailure(Issue.STALE)
        fun current() {
            if (practice.owner !== api.client || !api.current()) throw MeFailure(Issue.SESSION)
        }
        current()
        if (!practice.includes(shown) || matches(shown)) throw MeFailure(Issue.INVALID)
        when (this) {
            is Birth -> {
                if (name != null && name !in practice.names) throw MeFailure(Issue.INVALID)
                if (month != null) {
                    if (month !in practice.months) throw MeFailure(Issue.INVALID)
                    if (!practiceAgeAllowed(month,practice.now,shown.minAge)) throw MeFailure(Issue.UNDER_AGE)
                }
            }
            is Needs -> if (!practice.needs.containsAll(values) || !helpCodes.containsAll(help) ||
                other != null && ("other" !in values || other !in practice.otherOptions)) throw MeFailure(Issue.INVALID)
        }
        val before = api.profile()
        if (before.name != shown.name || before.birth != shown.birth || before.help != shown.help ||
            before.needs != shown.needs || before.other != shown.other || before.updated != shown.updated ||
            before.minAge != shown.minAge || before.consents != shown.consents) throw MeFailure(Issue.CONFLICT)
        current()
        submitted = true
        val receipt = when (this) {
            is Birth -> practice.birth(shown,month,name)
            is Needs -> practice.optional(shown,values,other,consentVersion,help.takeIf { it != shown.help })
        }
        current()
        if (!matches(receipt)) throw MeFailure(Issue.UNKNOWN)
        val result = try { api.profile() } catch (e: MeFailure) {
            current()
            throw MeFailure(Issue.UNKNOWN)
        }
        current()
        if (!matches(result) || result.updated == null || result.updated != receipt.updated ||
            result.consents != receipt.consents) throw MeFailure(Issue.UNKNOWN)
        result.needs.forEach { code ->
            val actual = result.consents[code] ?: throw MeFailure(Issue.UNKNOWN)
            if (this is Needs && code in additions) {
                if (actual.version != PRACTICE_CONSENT || actual == shown.consents[code])
                    throw MeFailure(Issue.UNKNOWN)
            } else if (actual != shown.consents[code]) throw MeFailure(Issue.UNKNOWN)
        }
        return result
    }
}

internal fun ProfilePractice.includes(profile: Profile) =
    (profile.name == null || profile.name in names) &&
    (profile.birth == null || profile.birth in months) &&
    needs.containsAll(profile.needs) && needCodes.containsAll(needs) &&
    (profile.other == null || profile.other in otherOptions)
