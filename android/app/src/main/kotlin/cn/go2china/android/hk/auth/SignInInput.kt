package cn.go2china.android.hk.auth

import java.text.Normalizer

// The short local list used by LioPasswordInput in build 105. Server policy still applies.
private val common = setOf(
    "password", "password1", "password12", "password123", "password!", "passw0rd", "p@ssw0rd", "p@ssword",
    "12345678", "123456789", "1234567890", "0123456789", "87654321", "987654321", "11111111", "00000000",
    "88888888", "66666666", "99999999", "12121212", "11223344", "12341234", "123123123", "147258369",
    "qwertyui", "qwertyuiop", "qwerty123", "qwer1234", "1234qwer", "qwe123456", "123qweasd", "1q2w3e4r",
    "q1w2e3r4", "1qaz2wsx", "zaq12wsx", "asdfghjkl", "asdf1234", "zxcvbnm1", "abc12345", "abcd1234",
    "abc123456", "123456abc", "a1234567", "a12345678", "a123456789", "aa123456", "qq123456", "iloveyou",
    "iloveyou1", "woaini1314", "5201314520", "1314520520", "sunshine", "princess", "football", "baseball",
    "basketball", "superman", "batman123", "starwars", "whatever", "computer", "internet", "trustno1",
    "letmein1", "welcome1", "welcome123", "admin123", "administrator", "monkey123", "dragon123", "shadow123",
    "michael1", "jennifer", "master123", "football1", "charlie1", "changeme", "default1", "login123",
    "go2china", "go2china1", "go2china123", "lio12345",
)

internal class SetupRules(password: String, email: String) {
    private val normalized = Normalizer.normalize(password, Normalizer.Form.NFKC)
    val length = normalized.codePointCount(0, normalized.length) in 8..128 && normalized.none { it.isISOControl() }
    val different = normalized.isNotEmpty() &&
        !normalized.trim().equals(Normalizer.normalize(email.trim(), Normalizer.Form.NFKC), true)
    val uncommon = normalized.isNotEmpty() && normalized.lowercase() !in common
    val ready = length && different && uncommon
}

// Only a single unambiguous six-digit group may be extracted from pasted text.
private val group = Regex("(?<![0-9])(?<![0-9][ -])[0-9](?:[ -]?[0-9]){5}(?![ -]?[0-9])")
internal fun codeDigits(text: String): String? {
    val groups = group.findAll(text).map { it.value.filter { c -> c in '0'..'9' } }.distinct().take(2).toList()
    if (groups.isNotEmpty()) return groups.singleOrNull()
    if (text.any { it !in '0'..'9' && it != '-' && !it.isWhitespace() }) return null
    return text.filter { it in '0'..'9' }.takeIf { it.length <= 6 }
}
