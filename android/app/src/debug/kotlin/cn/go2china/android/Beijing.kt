package cn.go2china.android

import java.security.MessageDigest

enum class Language {
    ZH, EN;
    operator fun invoke(zh: String, en: String) = if (this == ZH) zh else en
}

data class Stop(val day: Int, val time: String, val before: String, val after: String) {
    fun label(language: Language, indoors: Boolean): String {
        val name = if (indoors) after else before
        return language(name.substringBefore(" / "), name.substringAfter(" / "))
    }
}

// Both variants and the driver destination are bundled, immutable and offline.
// A saved version pins this exact resource, even across reinstalls over an existing build.
object Beijing {
    private val bytes = checkNotNull(javaClass.getResourceAsStream("/beijing.tsv")).use { it.readBytes() }
    val fingerprint: ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)
    private val rows = bytes.decodeToString().trimEnd().lines().map { it.split('\t') }
    val hotel = rows.first()[1]
    val address = rows.first()[2]
    val stops = rows.drop(1).map { (day, time, before, after) -> Stop(day.toInt(), time, before, after) }
    val afternoon = stops.single { it.before != it.after }
    val dinner = stops.single { it.day == 2 && it.time == "18:30" }
}
