package cn.go2china.android.hk.me

import androidx.compose.runtime.staticCompositionLocalOf
import cn.go2china.android.hk.core.HkClient
import java.time.YearMonth
import java.time.temporal.ChronoUnit

// Implemented and provided only by the offline scenario host. This is not a role on HkClient.
// No arbitrary birth or need text comes from the UI. The host also checks its closed catalog.
internal interface ProfilePractice {
    val owner: HkClient
    val now: YearMonth
    val names: List<String>
    val months: List<String>
    val needs: Set<String>
    val otherOptions: List<String>

    // The host must compare the original snapshot and fail without changing it on rejection.
    // Null month clears it. Null preferredName and help leave those fields unchanged.
    fun birth(shown: Profile, month: String?, preferredName: String? = null): Profile
    fun optional(shown: Profile, needs: Set<String>, other: String?, consentVersion: String?,
                 help: Set<String>? = null): Profile
}

internal val LocalProfilePractice = staticCompositionLocalOf<ProfilePractice?> { null }
internal const val PRACTICE_CONSENT = "me-profile-text.2"

internal fun practiceAgeAllowed(month: String, now: YearMonth, minAge: Long): Boolean {
    require(minAge in 13..120 && month.matches(Regex("(19|20)[0-9]{2}-(0[1-9]|1[0-2])")))
    val months = ChronoUnit.MONTHS.between(YearMonth.parse(month),now)
    require(months >= 0)
    return months > minAge * 12
}
