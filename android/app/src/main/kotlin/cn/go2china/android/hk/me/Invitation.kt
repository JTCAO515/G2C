package cn.go2china.android.hk.me

import java.util.UUID

internal val popularCities = listOf("beijing","shanghai","chengdu","hangzhou","xian","chongqing","guangzhou","shenzhen")
internal fun <T> orderStamps(rows: List<T>, key: (T) -> String): List<T> {
    val all = rows.distinctBy(key).filter { key(it) != "lio" }
    val byId = all.associateBy(key)
    return popularCities.mapNotNull(byId::get) + all.filterNot { key(it) in popularCities }
}

// Public invitation label, never an invite credential or an account identifier.
internal fun newSource() = "SRC-" + UUID.randomUUID().toString().replace("-","").take(12).uppercase()
// More restrictive than profile display: never offer invite codes, handles, emails, links or numbers.
private fun safeSignature(text: String,limit: Int) =
    text.matches(Regex("[\\p{L}\\p{M} ’'-]{1,$limit}")) && text.any(Char::isLetter)

// One active, explicitly read profile. No profile, credential or account reference goes into the image.
internal class InvitationNickname private constructor(private val owner: MeApi,private val name: String) {
    @Volatile private var active = true
    fun revoke() { active = false }
    fun current(api: MeApi): String? = name.takeIf { active && api === owner && owner.current() }
    fun matches(read: Profile,api: MeApi) = read.name != null && read.name == current(api)

    companion object {
        fun fromRequestedProfile(api: MeApi,profile: Profile): InvitationNickname? {
            val name = profile.name ?: return null
            if (!api.current() || !safeSignature(name,30) || name.equals(api.client.scope,ignoreCase = true)) return null
            return InvitationNickname(api,name)
        }
    }
}

internal data class PostcardKey(
    val source: String,val city: String,val language: String,val signature: String?,
    val signatureRevision: Long = 0,
) {
    init {
        require(source.matches(Regex("SRC-[0-9A-F]{12}")))
        require(signature == null || safeSignature(signature,30))
    }
    override fun toString() = "PostcardKey(redacted)"
}

internal class InvitationDraft(val language: String,private val owner: MeApi? = null) {
    private val source = newSource()
    private var revision = 0L
    @Volatile private var approved: InvitationNickname? = null
    @Volatile var selected = PostcardKey(source,"beijing",language,null)
        private set

    fun select(city: String, signature: String? = null): PostcardKey {
        require(signature == null || signature.codePointCount(0,signature.length) <= 24)
        val next = PostcardKey(source,city,language,signature)
        if (approved != null) revision++
        selected = next.copy(signatureRevision = if (signature == null) 0 else revision)
        approved = null
        return selected
    }

    fun signAs(nickname: InvitationNickname): PostcardKey {
        val text = owner?.let(nickname::current) ?: throw MeFailure(Issue.SESSION)
        approved = nickname
        selected = PostcardKey(source,selected.city,language,text,++revision)
        return selected
    }

    fun move(city: String): PostcardKey {
        if (!canUse(selected,true)) return select(city)
        selected = selected.copy(city = city)
        return selected
    }

    fun usingNickname() = approved != null

    fun canUse(rendered: PostcardKey?,current: Boolean): Boolean {
        if (!current || owner?.current() == false || rendered == null || rendered != selected) return false
        val choice = approved ?: return true
        return owner != null && rendered.signature != null && choice.current(owner) == rendered.signature
    }
}
