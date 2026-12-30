package cn.go2china.android.hk.trips

import java.text.Normalizer

/**
 * Pure Simplified Chinese BrightFace ShowCard model and fail-closed factory (B113-C).
 *
 * Non-negotiable invariants enforced by code and JUnit tests:
 * 1. Pure Simplified Chinese only on the local-facing surface: ZERO Latin (`A-Za-z`),
 *    ZERO Japanese Kana (`\u3040-\u30FF`), ZERO Korean Hangul (`\uAC00-\uD7AF`),
 *    and ZERO Cyrillic (`\u0400-\u052F`).
 * 2. Zero double greeting (`您好` count <= 1) — mirrors iOS `#2676` BrightFace rules.
 * 3. Strictly single closing thanks (`thanksCount == 1`, counting `谢谢` / `多谢` / `感谢`)
 *    so local drivers/staff never see missing thanks (`0`) or double thanks (`>= 2`).
 * 4. Fail-closed PII guard:
 *    - Driver / Hotel / General / FrontDesk / Help / Phrase cards reject any private leak
 *      via [PublicShowCardSanitizer.containsPrivateLeak] (passport, phone, room, PNR, email,
 *      legal names, private notes, medical/allergy raw quotes).
 *    - Explicitly confirmed Allergy / Menu cards still strictly reject all identity/contact/
 *      room/booking PII via [containsIdentityOrContactPii] while permitting confirmed Chinese
 *      allergen/diet phrases.
 */
private data class BrightFaceLines(
    val greetingZh: String?,
    val leadZh: String?,
    val mainZh: String,
    val detailsZh: List<String>,
    val noteZh: String?,
    val closingZh: String?,
)

enum class BrightFaceKind {
    DRIVER,
    HOTEL,
    GENERAL,
    FRONT_DESK,
    HELP,
    ALLERGY,
    MENU_ORDER,
    PHRASE,
}

enum class BrightFaceHelpKind {
    GENERAL,
    LANGUAGE,
    MEDICAL,
    POLICE,
}

data class BrightFaceShowCard(
    val kind: BrightFaceKind,
    val greetingZh: String?,
    val leadZh: String?,
    val mainZh: String,
    val detailsZh: List<String> = emptyList(),
    val noteZh: String? = null,
    val closingZh: String? = null,
) {
    val allChineseLines: List<String>
        get() = buildList {
            greetingZh?.takeIf { it.isNotBlank() }?.let(::add)
            leadZh?.takeIf { it.isNotBlank() }?.let(::add)
            add(mainZh)
            detailsZh.filter { it.isNotBlank() }.forEach(::add)
            noteZh?.takeIf { it.isNotBlank() }?.let(::add)
            closingZh?.takeIf { it.isNotBlank() }?.let(::add)
        }

    val renderedText: String
        get() = allChineseLines.joinToString("\n")

    val greetingCount: Int
        get() = countGreetings(renderedText)

    val thanksCount: Int
        get() = countThanks(renderedText)

    init {
        require(mainZh.isNotBlank()) { "BrightFace mainZh must not be blank" }
        val lines = allChineseLines
        for (line in lines) {
            require(!containsControlOrBidi(line)) { "BrightFace forbids control/BiDi characters" }
            require(!containsForeignScript(line)) { "BrightFace must be pure Simplified Chinese: $line" }
            if (kind == BrightFaceKind.ALLERGY || kind == BrightFaceKind.MENU_ORDER) {
                require(!containsIdentityOrContactPii(line)) { "BrightFace forbids identity/contact PII" }
            } else {
                require(!PublicShowCardSanitizer.containsPrivateLeak(line)) {
                    "BrightFace forbids private PII/medical leak"
                }
            }
        }
        require(greetingCount <= 1) { "BrightFace must not greet twice (got $greetingCount)" }
        require(thanksCount == 1) { "BrightFace must have strictly single thanks == 1 (got $thanksCount)" }
    }

    companion object {
        const val DEFAULT_CLOSING_ZH = "谢谢！"
        const val DRIVER_GREETING_ZH = "师傅您好，请送我到："
        const val HOTEL_GREETING_ZH = "师傅您好，请送我回这家酒店："
        const val GENERAL_GREETING_ZH = "您好："
        const val ALLERGY_CROSS_CONTACT_ZH = "请确认是否会交叉接触，本卡不保证食品安全。"

        private val THANKS_TOKENS = listOf("谢谢", "多谢", "感谢")
        private val TRAILING_THANKS_RE = Regex("[，,。！!、\\s]*(?:非常感谢|十分感谢|谢谢您|谢谢|多谢|感谢)[！!。.]*$")
        private val INLINE_THANKS_RE = Regex("(?:非常感谢|十分感谢|谢谢您|谢谢|多谢|感谢)[！!。，,]*")
        private val LEADING_HELLO_RE = Regex("^您好[，,：:！!\\s]*")
        private val ZERO_WIDTH_RE = Regex("[\\u200B-\\u200F\\u202A-\\u202E\\u2060-\\u2069\\uFEFF\\u00AD]")

        /** Identity/contact/booking/room PII patterns enforced even on confirmed allergy/menu cards. */
        private val IDENTITY_CONTACT_PII_PATTERNS: List<Regex> = listOf(
            Regex("(?i)(?<![A-Za-z])passport\\s*(?:no\\.?|number|id|#)?\\s*[:#：]?\\s*[A-Za-z0-9-]{4,16}"),
            Regex("(?:护照号?|证件号?)\\s*[:#：]?\\s*[A-Za-z0-9-]{4,18}|(?:护照号|证件号?)\\s*[:#：]"),
            Regex("(?<![A-Za-z0-9])E[A-HJ-NP-Z]\\d{7}(?!\\d)"),
            Regex("(?<![A-Za-z0-9])[EGPM]\\d{8}(?!\\d)"),
            Regex("(?<!\\d)\\d{17}[\\dXx](?!\\d)"),
            Regex("(?i)(?:phone|tel|mobile|手机|电话)\\s*[:#：]?\\s*[+\\d\\-.()\\s]{6,}"),
            Regex("(?<!\\d)(?:(?:\\+|00)?86[\\s\\-.]?)?1[3-9]\\d[\\s\\-.]?\\d{4}[\\s\\-.]?\\d{4}(?!\\d)"),
            Regex("\\+\\d{1,3}[\\s\\-.]?\\(?\\d{2,4}\\)?[\\s\\-.]?\\d{3,4}[\\s\\-.]?\\d{3,4}"),
            Regex("(?<!\\d)(?:0\\d{2,3}[\\-\\s]\\d{7,8}|\\(0\\d{2,3}\\)\\s*\\d{7,8})(?!\\d)"),
            Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher)\\s*(?:no\\.?|number|id|ref|code|#)?\\s*[:#：]+\\s*[A-Za-z0-9-]{3,}"),
            Regex("(?:预订号|预定号|预约码|确认码|确认号|订单编号|订单号|取票码|验证码|密码)\\s*[:#：]?\\s*[A-Za-z0-9-]{3,}"),
            Regex("(?i)(?<![A-Za-z])(?:room|rm|suite)\\.?\\s*(?:no\\.?|#)?\\s*[:#：]?\\s*(?:[A-Za-z]{1,2}[-\\s]?\\d{2,5}[A-Za-z]?|\\d{1,3}-\\d{2,4}[A-Za-z]?|\\d{2,5}[A-Za-z]?)(?![A-Za-z0-9])"),
            Regex("(?:房间号?|房号)\\s*[:#：]?\\s*(?:[A-Za-z]{1,2}[-\\s]?\\d{2,5}[A-Za-z]?|\\d{1,3}-\\d{2,4}[A-Za-z]?|\\d{2,5}[A-Za-z]?)|(?<![A-Za-z0-9])(?:[A-Za-z]?\\d{2,5}|\\d{1,3}-\\d{2,4})[A-Za-z]?\\s*[室房]|(?<!\\d)\\d{1,2}楼\\d{3,4}(?!\\d)"),
            Regex("(?:旅客姓名|真实姓名|姓名|住客|预订人|入住人|私密备注|私人备注)\\s*[:：]|私密备注"),
            Regex("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}"),
        )

        fun containsForeignScript(text: String): Boolean {
            var i = 0
            while (i < text.length) {
                val cp = text.codePointAt(i)
                val isLatin = cp in 0x0041..0x005A || cp in 0x0061..0x007A ||
                    cp in 0x00C0..0x024F || cp in 0xFF21..0xFF3A || cp in 0xFF41..0xFF5A
                val isKana = cp in 0x3040..0x30FF || cp in 0x31F0..0x31FF || cp in 0xFF66..0xFF9F
                val isHangul = cp in 0x1100..0x11FF || cp in 0x3130..0x318F || cp in 0xAC00..0xD7AF
                val isCyrillic = cp in 0x0400..0x052F
                if (isLatin || isKana || isHangul || isCyrillic) return true
                i += Character.charCount(cp)
            }
            return false
        }

        fun containsControlOrBidi(text: String): Boolean {
            var i = 0
            while (i < text.length) {
                val cp = text.codePointAt(i)
                if ((cp <= 0x1F && cp != '\n'.code) || cp == 0x7F ||
                    cp in 0x202A..0x202E || cp in 0x2066..0x2069 ||
                    cp == '<'.code || cp == '>'.code
                ) {
                    return true
                }
                i += Character.charCount(cp)
            }
            return false
        }

        fun containsIdentityOrContactPii(text: String): Boolean {
            val normalized = ZERO_WIDTH_RE.replace(Normalizer.normalize(text, Normalizer.Form.NFKC), "")
            return IDENTITY_CONTACT_PII_PATTERNS.any { it.containsMatchIn(normalized) }
        }

        fun countGreetings(text: String): Int = countOccurrences(text, "您好")

        fun countThanks(text: String): Int = THANKS_TOKENS.sumOf { countOccurrences(text, it) }

        private fun countOccurrences(haystack: String, needle: String): Int {
            var count = 0
            var idx = haystack.indexOf(needle)
            while (idx >= 0) {
                count++
                idx = haystack.indexOf(needle, idx + needle.length)
            }
            return count
        }

        private fun stripDuplicateGreeting(greeting: String?, lead: String?, main: String): Triple<String?, String?, String> {
            var g = greeting?.trim()?.takeIf { it.isNotEmpty() }
            val l = lead?.trim()?.takeIf { it.isNotEmpty() }
            var m = main.trim()
            if (l != null && countGreetings(l) > 0) {
                g = null
            }
            if (g != null && countGreetings(g) > 0 && countGreetings(m) > 0) {
                val stripped = LEADING_HELLO_RE.replace(m, "").trim()
                if (stripped.isNotEmpty()) {
                    m = stripped
                } else {
                    g = null
                }
            }
            return Triple(g, l, m)
        }

        private fun normalizeSingleThanks(
            greeting: String?,
            lead: String?,
            main: String,
            details: List<String>,
            note: String?,
        ): BrightFaceLines {
            var m = main
            var d = details
            var n = note
            val bodyJoined = buildList {
                greeting?.let(::add)
                lead?.let(::add)
                add(m)
                addAll(d)
                n?.let(::add)
            }.joinToString("\n")
            val existing = countThanks(bodyJoined)
            return when {
                existing == 0 -> BrightFaceLines(greeting, lead, m, d, n, DEFAULT_CLOSING_ZH)
                existing == 1 -> BrightFaceLines(greeting, lead, m, d, n, null)
                else -> {
                    // Deduplicate excess thanks occurrences cleanly, then append a single canonical closing.
                    val strippedMain = stripAllThanks(m)
                    m = strippedMain.ifEmpty { DEFAULT_CLOSING_ZH }
                    d = d.map { stripAllThanks(it) }.filter { it.isNotEmpty() }
                    n = n?.let(::stripAllThanks)?.takeIf { it.isNotEmpty() }
                    val remaining = countThanks(
                        buildList {
                            greeting?.let(::add)
                            lead?.let(::add)
                            add(m)
                            addAll(d)
                            n?.let(::add)
                        }.joinToString("\n"),
                    )
                    val closing = if (remaining == 0) DEFAULT_CLOSING_ZH else null
                    BrightFaceLines(greeting, lead, m, d, n, closing)
                }
            }
        }

        private fun stripAllThanks(text: String): String {
            val withoutTrailing = TRAILING_THANKS_RE.replace(text, "").trim()
            val cleaned = INLINE_THANKS_RE.replace(withoutTrailing, "").trim()
            return cleaned.trimEnd('，', ',', '、').trim()
        }

        private fun cleanPureChinesePublicLine(raw: String?): String? {
            val scrubbed = PublicShowCardSanitizer.sanitizePublicText(raw) ?: return null
            if (containsControlOrBidi(scrubbed) || containsForeignScript(scrubbed)) return null
            return scrubbed.takeIf { it.containsHan() }
        }

        fun forDriver(
            destinationZh: String?,
            addressZh: String? = null,
            landmarkZh: String? = null,
            pickupNoteZh: String? = null,
        ): BrightFaceShowCard? {
            val cleanDest = cleanPureChinesePublicLine(destinationZh) ?: return null
            val details = buildList {
                cleanPureChinesePublicLine(addressZh)?.takeIf { it != cleanDest }?.let(::add)
                cleanPureChinesePublicLine(landmarkZh)?.takeIf { it != cleanDest }?.let { add("地标：$it") }
                cleanPureChinesePublicLine(pickupNoteZh)?.let { add("提示：$it") }
            }
            return buildSafely(
                kind = BrightFaceKind.DRIVER,
                greetingZh = DRIVER_GREETING_ZH,
                leadZh = null,
                mainZh = cleanDest,
                detailsZh = details,
                noteZh = null,
            )
        }

        fun forHotel(hotelNameZh: String?, addressZh: String? = null): BrightFaceShowCard? {
            val cleanHotel = cleanPureChinesePublicLine(hotelNameZh) ?: return null
            val details = listOfNotNull(cleanPureChinesePublicLine(addressZh)?.takeIf { it != cleanHotel })
            return buildSafely(
                kind = BrightFaceKind.HOTEL,
                greetingZh = HOTEL_GREETING_ZH,
                leadZh = null,
                mainZh = cleanHotel,
                detailsZh = details,
                noteZh = null,
            )
        }

        fun forHelp(helpKind: BrightFaceHelpKind): BrightFaceShowCard {
            val main = when (helpKind) {
                BrightFaceHelpKind.GENERAL -> "我需要帮助，可以帮我联系这里的工作人员吗？"
                BrightFaceHelpKind.LANGUAGE -> "我不会说中文，可以帮我找一位会说英语的人吗？"
                BrightFaceHelpKind.MEDICAL -> "我身体不舒服需要看医生，可以帮我叫急救车或告诉我最近的正规医院吗？"
                BrightFaceHelpKind.POLICE -> "我遇到紧急情况，可以帮我联系警方吗？"
            }
            return requireNotNull(
                buildSafely(
                    kind = BrightFaceKind.HELP,
                    greetingZh = GENERAL_GREETING_ZH,
                    leadZh = null,
                    mainZh = main,
                    detailsZh = emptyList(),
                    noteZh = null,
                ),
            )
        }

        fun forPhrase(phraseZh: String?, greetingZh: String? = GENERAL_GREETING_ZH): BrightFaceShowCard? {
            val clean = cleanPureChinesePublicLine(phraseZh) ?: return null
            return buildSafely(
                kind = BrightFaceKind.PHRASE,
                greetingZh = greetingZh,
                leadZh = null,
                mainZh = clean,
                detailsZh = emptyList(),
                noteZh = null,
            )
        }

        fun forAllergy(
            allergenNamesZh: List<String>,
            dietRequestsZh: List<String> = emptyList(),
        ): BrightFaceShowCard? {
            val cleanAllergens = allergenNamesZh.map { it.trim() }
                .filter { it.isNotEmpty() && it.containsHan() && !containsForeignScript(it) && !containsIdentityOrContactPii(it) && !containsControlOrBidi(it) }
                .distinct()
            val cleanDiet = dietRequestsZh.map { it.trim() }
                .filter { it.isNotEmpty() && it.containsHan() && !containsForeignScript(it) && !containsIdentityOrContactPii(it) && !containsControlOrBidi(it) }
                .distinct()
            if (cleanAllergens.isEmpty() && cleanDiet.isEmpty()) return null
            val main = if (cleanAllergens.isNotEmpty()) {
                val names = cleanAllergens.joinToString("、")
                "我们这桌有人对${names}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。"
            } else {
                cleanDiet.first()
            }
            val details = if (cleanAllergens.isNotEmpty()) cleanDiet else cleanDiet.drop(1)
            return buildSafely(
                kind = BrightFaceKind.ALLERGY,
                greetingZh = GENERAL_GREETING_ZH,
                leadZh = null,
                mainZh = main,
                detailsZh = details,
                noteZh = ALLERGY_CROSS_CONTACT_ZH,
            )
        }

        private fun buildSafely(
            kind: BrightFaceKind,
            greetingZh: String?,
            leadZh: String?,
            mainZh: String,
            detailsZh: List<String>,
            noteZh: String?,
        ): BrightFaceShowCard? {
            val (g, l, m) = stripDuplicateGreeting(greetingZh, leadZh, mainZh)
            val lines = normalizeSingleThanks(g, l, m, detailsZh, noteZh)
            return try {
                BrightFaceShowCard(
                    kind = kind,
                    greetingZh = lines.greetingZh,
                    leadZh = lines.leadZh,
                    mainZh = lines.mainZh,
                    detailsZh = lines.detailsZh,
                    noteZh = lines.noteZh,
                    closingZh = lines.closingZh,
                )
            } catch (_: IllegalArgumentException) {
                null
            }
        }
    }
}
