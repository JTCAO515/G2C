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
internal data class PostcardKey(val source: String,val city: String,val language: String,val signature: String?) {
    init {
        require(source.matches(Regex("SRC-[0-9A-F]{12}")))
        require(signature == null || signature.matches(Regex("[\\p{L}\\p{M} ’'-]{1,24}")) &&
            signature.any { it.isLetter() })
    }
    override fun toString() = "PostcardKey(redacted)"
}

internal class InvitationDraft(val language: String) {
    private val source = newSource()
    var selected = PostcardKey(source,"beijing",language,null)
        private set
    fun select(city: String, signature: String? = null): PostcardKey =
        PostcardKey(source,city,language,signature).also { selected = it }

    fun canUse(rendered: PostcardKey?, current: Boolean) = current && rendered == selected
}
