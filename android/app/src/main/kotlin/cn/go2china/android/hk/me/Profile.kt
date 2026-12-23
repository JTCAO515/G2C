package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkRequest
import com.google.gson.JsonObject
import java.time.Instant
import java.time.YearMonth
import java.time.ZoneOffset

internal val helpCodes = setOf("plan_trip", "translate", "pay_transport", "food", "emergency")
internal val needCodes = setOf("vegetarian", "halal", "allergy", "reduced_mobility", "with_children", "with_seniors", "other")
private val textVersion = Regex("[A-Za-z0-9._:-]{1,64}")
internal val avatars = setOf("panda", "monkey", "koi", "crane", "lantern", "xiaolongbao", "train", "teapot",
    "dragon", "rabbit", "cat", "yak", "tiger", "deer", "camel", "swallow")

internal data class NeedConsent(val version: String,val recordedAt: Instant) {
    override fun toString() = "NeedConsent(redacted)"
}

internal class Profile(
    val name: String?, val birth: String?, val help: Set<String>, val needs: Set<String>,
    val other: String?, val updated: Instant?, val minAge: Long,
    val consents: Map<String,NeedConsent> = emptyMap(),
)
private fun String.clean(limit: Int) {
    require(isNotBlank() && this == trim() && codePointCount(0, length) <= limit && none { it.isISOControl() || it == '\u2028' || it == '\u2029' })
}
private fun checkMonth(value: String) {
    require(value.matches(Regex("(19|20)[0-9]{2}-(0[1-9]|1[0-2])")))
    require(YearMonth.parse(value) <= YearMonth.now(ZoneOffset.UTC))
}
private fun profileReply(j: JsonObject): Profile = with(j) {
    exact("version","preferred_name","birth_year_month","help_with","needs","needs_other","updated_at","min_age")
    one("version", "ME-PROFILE.1")
    val needs = linkedMapOf<String,NeedConsent>()
    list("needs").forEach {
        with(it.obj().exact("code","consented_at","consent_text_version")) {
            val code = str("code")
            require(code in needCodes && code !in needs)
            val version = str("consent_text_version")
            require(textVersion.matches(version))
            needs[code] = NeedConsent(version,requireNotNull(stamp("consented_at")))
        }
    }
    val other = optional("needs_other")?.also { it.clean(60) }
    require(other == null || "other" in needs)
    Profile(optional("preferred_name")?.also { it.clean(30) }, optional("birth_year_month")?.also(::checkMonth),
        strings("help_with", helpCodes), needs.keys, other, stamp("updated_at"),
        number("min_age", 13).also { require(it <= 120) }, needs)
}

internal sealed class ProfileEdit(val api: MeApi) {
    val action = id()
    class Name(api: MeApi, val value: String?) : ProfileEdit(api)
    class Birth(api: MeApi, val value: String?) : ProfileEdit(api)
    class Help(api: MeApi, val values: Set<String>) : ProfileEdit(api)
    class Needs(api: MeApi, val values: Set<String>, val other: String?, val consent: String?) : ProfileEdit(api)
}
internal fun MeApi.profile(edit: ProfileEdit? = null): Profile {
    val path = "/v4/me/profile"
    if (edit == null) return send(HkRequest("GET", path), decode = ::profileReply)
    checkOwner(edit.api)
    if (!isolated && (edit !is ProfileEdit.Name && edit !is ProfileEdit.Help || edit is ProfileEdit.Name && edit.value == null)) throw MeFailure(Issue.ISOLATED_ONLY)
    val fields = mutableListOf<Pair<String, Any?>>("version" to "ME-PROFILE.1")
    when (edit) {
        is ProfileEdit.Name -> fields += "preferred_name" to edit.value?.also { it.clean(30) }
        is ProfileEdit.Birth -> fields += "birth_year_month" to edit.value?.also(::checkMonth)
        is ProfileEdit.Help -> fields += "help_with" to edit.values.also { require(helpCodes.containsAll(it)) }
        is ProfileEdit.Needs -> {
            require(needCodes.containsAll(edit.values) && (edit.other == null || "other" in edit.values))
            fields += "needs" to edit.values
            fields += "needs_other" to edit.other?.also { it.clean(60) }
            if (edit.values.isNotEmpty()) fields += "consent_text_version" to
                requireNotNull(edit.consent).also { require(textVersion.matches(it)) }
        }
    }
    return send(HkRequest("PUT", path, bytes(*fields.toTypedArray()), maxRequestBytes = 4096), edit.action) {
        val p = profileReply(it)
        require(when (edit) {
            is ProfileEdit.Name -> p.name == edit.value
            is ProfileEdit.Birth -> p.birth == edit.value
            is ProfileEdit.Help -> p.help == edit.values
            is ProfileEdit.Needs -> p.needs == edit.values && p.other == edit.other
        })
        p
    }
}

internal class AvatarEdit(val api: MeApi, val selection: String?) {
    val action = id()
    init { require(selection == null || selection in avatars) }
}
internal fun MeApi.avatar(edit: AvatarEdit? = null): String? {
    val path = "/v4/me/avatar"
    val request = if (edit == null) HkRequest("GET", path) else {
        checkOwner(edit.api)
        if (!isolated && edit.selection == null) throw MeFailure(Issue.ISOLATED_ONLY)
        HkRequest("PUT", path, bytes("version" to "ME-AVATAR.1", "avatar_id" to edit.selection), maxRequestBytes = 256)
    }
    return send(request, edit?.action) {
        it.exact("version", "avatar_id").one("version", "ME-AVATAR.1")
        val raw = it.optional("avatar_id")
        if (edit != null) require(raw == edit.selection)
        raw?.takeIf(avatars::contains)
    }
}
internal fun MeApi.memoryUpdate() = send(HkRequest("GET", "/v4/me/memory-updates")) {
    it.envelope("ME-MEMORY-UPDATES.1", "memory_updated_at")
    it.optional("memory_updated_at")?.let { value -> require(value.matches(Regex("""\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}\+00:00"""))) }
    it.stamp("memory_updated_at")
}

internal enum class ConsentKind(val path: String, val version: String, val copy: String) {
    MEMORY("/v1/lio/memory/consent", "LIO-memory-consent.1", "memory-2026-11"),
    REVIEW("/v1/lio/chat-review/consent", "LIO-chat-review-consent.1", "chat-review-2026-12")
}
internal enum class PrivacyDecision { AGREE, WITHDRAW }
internal class ConsentChoice(val api: MeApi, val kind: ConsentKind, val grant: Boolean, val reviewed: Consent? = null) {
    val action = id()
    val body get() = bytes("version" to kind.version, "state" to if (grant) "granted" else "withdrawn",
        "consent_text_version" to kind.copy, "request_id" to action)
}
internal class Consent(val recorded: Boolean, val granted: Boolean, val outdated: Boolean, val changed: Instant?)
internal fun MeApi.choose(kind: ConsentKind, reviewed: Consent, decision: PrivacyDecision): Consent {
    val grant = decision == PrivacyDecision.AGREE
    if (grant == reviewed.granted && !(reviewed.outdated && !grant)) throw MeFailure(Issue.STALE)
    return consent(kind,ConsentChoice(this,kind,grant,reviewed))
}
internal fun decodeConsent(j: JsonObject, kind: ConsentKind, choice: ConsentChoice?): Consent = with(j) {
    exact("version", "state", "recorded", "changed_at", "consent_text_version")
    one("version", kind.version)
    val recorded = flag("recorded")
    val grant = one("state", "granted", "withdrawn") == "granted"
    val copy = optional("consent_text_version")
    require(recorded == (stamp("changed_at") != null) && recorded == (copy != null))
    require((!grant || recorded) && (copy == null || copy.matches(textVersion)))
    if (choice != null) require(recorded && grant == choice.grant && (!grant || copy == kind.copy))
    val changed = stamp("changed_at")
    choice?.reviewed?.changed?.let { require(changed != null && changed >= it) }
    Consent(recorded, grant && copy == kind.copy, grant && copy != kind.copy, changed)
}
