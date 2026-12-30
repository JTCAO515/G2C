package cn.go2china.android.hk.trips

import java.text.Normalizer

/**
 * Pure Simplified Chinese BrightFace ShowCard model and fail-closed factory (B113-C).
 *
 * Non-negotiable invariants enforced by code and JUnit tests:
 * 1. Pure Simplified Chinese only on the local-facing surface (NFKC + UnicodeScript verification):
 *    ZERO Latin/English prose, mathematical styled letters, circled alphanumerics, Greek, Arabic,
 *    Thai, Japanese Kana, Korean Hangul, or Cyrillic. For driver/hotel cards only, genuine mainland
 *    Chinese landmark/transit/building codes (e.g. `T3`, `A口`, `IFS`, `K11`, `SKP`, `SOHO`, `CBD`,
 *    `M50`, and bundled `LioPlaces.v1.json` proper brand names) are permitted strictly alongside Han.
 * 2. Zero double greeting (`您好` + `你好` total count <= 1) — mirrors iOS `#2676` BrightFace rules.
 * 3. Strictly single closing thanks (`thanksCount == 1`, counting `谢谢` / `多谢` / `感谢`)
 *    so local drivers/staff never see missing thanks (`0`) or double thanks (`>= 2`).
 * 4. Fail-closed PII guard:
 *    - Driver / Hotel / General / FrontDesk / Help / Phrase cards reject any private leak
 *      via [PublicShowCardSanitizer.containsPrivateLeak] (passport, phone, room, PNR, email,
 *      WeChat ID, legal names, private notes, medical/allergy raw quotes).
 *    - Explicitly confirmed Allergy / Menu cards still strictly reject all identity/contact/
 *      room/booking/WeChat PII via [containsIdentityOrContactPii] while permitting confirmed
 *      Chinese allergen/diet phrases.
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

enum class BrightFaceRejectReason {
    PII_DETECTED,
    NON_CHINESE_UNSUPPORTED,
    INVALID_CONTENT,
}

sealed interface BrightFaceResult {
    data class Ready(val card: BrightFaceShowCard) : BrightFaceResult
    data class Rejected(val reason: BrightFaceRejectReason) : BrightFaceResult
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

    val allowsChineseLandmarkCodes: Boolean
        get() = kind == BrightFaceKind.DRIVER || kind == BrightFaceKind.HOTEL

    init {
        require(mainZh.isNotBlank()) { "BrightFace mainZh must not be blank" }
        val lines = allChineseLines
        for (line in lines) {
            require(!containsControlOrBidi(line)) { "BrightFace forbids control/format/BiDi characters" }
            require(!containsForeignScript(line, allowChineseLandmarkCodes = allowsChineseLandmarkCodes)) {
                "BrightFace must be pure Simplified Chinese: $line"
            }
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
        const val MENU_ORDER_GREETING_ZH = "您好，请帮我确认这些菜和价格："
        const val ALLERGY_CROSS_CONTACT_ZH = "请确认是否会交叉接触，本卡不保证食品安全。"
        const val MENU_ORDER_CROSS_CONTACT_ZH = "请本人直接与店员确认配料、做法及是否会交叉接触，本卡不保证食品安全。尚未下单或付款。"

        private val THANKS_TOKENS = listOf("谢谢", "多谢", "感谢")
        private val TRAILING_THANKS_RE = Regex("[，,。！!、\\s]*(?:非常感谢|十分感谢|谢谢您|谢谢|多谢|感谢)[！!。.]*$")
        private val INLINE_THANKS_RE = Regex("(?:非常感谢|十分感谢|谢谢您|谢谢|多谢|感谢)[！!。，,]*")
        private val ZERO_WIDTH_RE = Regex("[\\u200B-\\u200F\\u202A-\\u202E\\u2060-\\u2069\\uFEFF\\u00AD]")

        /**
         * Strict raw-ASCII allowlist of real mainland China terminal/exit/floor/mall codes and bundled
         * `LioPlaces.v1.json` proper venue brand tokens permitted ONLY alongside Han characters on
         * DRIVER / HOTEL cards. Mathematical styled/fullwidth/circled lookalikes never match this regex.
         */
        private val ALLOWED_CHINESE_LANDMARK_TOKENS_RE = Regex(
            "(?<![A-Za-z0-9])(?:" +
                "The Bay by Chef Fei|" +
                "IFS|K11|SKP|SOHO|CBD|APM|M50|Moxy|Patina|Ensue|TIVANO|" +
                "T[1-9]|[BL][1-9]|[1-9][0-9]?F|" +
                "[A-Z][0-9]{0,2}(?=出口|[口座栋区馆楼层厅门站期])" +
                ")(?![A-Za-z0-9])",
        )

        /** Identity/contact/booking/room/WeChat PII patterns enforced even on confirmed allergy/menu cards. */
        private val IDENTITY_CONTACT_PII_PATTERNS: List<Regex> = listOf(
            Regex("(?i)(?<![A-Za-z])passport\\s*(?:no\\.?|number|id|#)?\\s*[:#：]?\\s*[A-Za-z0-9-]{4,16}"),
            Regex("(?:护照号?|证件号?)\\s*[:#：]?\\s*[A-Za-z0-9-]{4,18}|(?:护照号|证件号?)\\s*[:#：]"),
            Regex("(?<![A-Za-z0-9])E[A-HJ-NP-Z]\\d{7}(?!\\d)"),
            Regex("(?<![A-Za-z0-9])[EGPM]\\d{8}(?!\\d)"),
            Regex("(?<!\\d)\\d{17}[\\dXx](?!\\d)"),
            Regex("(?i)(?:phone|tel|mobile|手机|电话)\\s*[:#：]?\\s*[+\\d\\-.()\\s]{6,}"),
            Regex("(?<!\\d)(?:(?:\\+|00)?86[\\s\\-.]?)?1[3-9]\\d[\\s\\-.]?\\d{4}[\\s\\-.]?\\d{4}(?!\\d)"),
            Regex("\\+\\d{1,3}[\\s\\-.]?\\(?\\d{2,4}\\)?[\\s\\-.]?\\d{3,4}[\\s\\-.]?\\d{3,4}"),
            Regex("(?<!\\d)(?:\\(\\d{3}\\)\\s*|\\d{3}[\\-.])\\d{3}[\\-.]\\d{4}(?!\\d)"),
            Regex("(?<!\\d)(?:0\\d{2,3}[\\-\\s]\\d{7,8}|\\(0\\d{2,3}\\)\\s*\\d{7,8})(?!\\d)"),
            Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher)\\s*(?:no\\.?|number|id|ref|code|#)?\\s*[:#：]+\\s*[A-Za-z0-9-]{3,}"),
            Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher)\\s+(?:no\\.?|number|id|ref|code|#)\\s*[A-Za-z0-9-]{3,}"),
            Regex("(?i)(?<![A-Za-z])(?:pnr|conf(?:irmation)?|booking|reservation|ref(?:erence)?|order|voucher|pin|password)\\s+(?=[A-Za-z0-9-]*\\d)[A-Za-z0-9-]{4,}"),
            Regex("(?i)(?<![A-Za-z])(?:pin|password)\\s*[:#：]\\s*\\S{3,}"),
            Regex("(?:预订号|预定号|预约码|确认码|确认号|订单编号|订单号|订单|取票码|验证码|密码)\\s*[:#：]?\\s*(?=[A-Za-z0-9-]*\\d)[A-Za-z0-9-]{3,}|(?:预订号|预定号|预约码|确认码|确认号|订单编号|订单号|取票码|验证码|密码)\\s*[:#：]\\s*[A-Za-z0-9-]{3,}"),
            Regex("(?i)(?<![A-Za-z])(?:room|rm|suite)\\.?\\s*(?:no\\.?|#)?\\s*[:#：]?\\s*(?:[A-Za-z]{1,2}[-\\s]?\\d{2,5}[A-Za-z]?|\\d{1,3}-\\d{2,4}[A-Za-z]?|\\d{2,5}[A-Za-z]?)(?![A-Za-z0-9])"),
            Regex("(?:房间号?|房号)\\s*[:#：]?\\s*(?:[A-Za-z]{1,2}[-\\s]?\\d{2,5}[A-Za-z]?|\\d{1,3}-\\d{2,4}[A-Za-z]?|\\d{2,5}[A-Za-z]?)|(?<![A-Za-z0-9])(?:[A-Za-z]?\\d{2,5}|\\d{1,3}-\\d{2,4})[A-Za-z]?\\s*(?:号房|[室房])|(?<!\\d)\\d{1,2}楼[\\s\\-]*\\d{3,4}(?!\\d)"),
            Regex("(?i)(?<![A-Za-z])(?:(?:guest|passenger|full|legal)\\s+name|guest|passenger|legal\\s*name|full\\s*name|name)\\s*[:：]"),
            Regex("(?i)(?<![A-Za-z])(?:(?:personal|private)\\s+notes?|notes?|secret|remarks?)\\s*[:：]"),
            Regex("(?:旅客姓名|真实姓名|姓名|住客|预订人|入住人|私密备注|私人备注|备注)\\s*[:：]|私密备注"),
            Regex("(?i)微信(?:号)?\\s*[:#：]?\\s*[A-Za-z0-9_-]{4,}|(?<![A-Za-z])wx\\s*[:#：]\\s*[A-Za-z0-9_-]{4,}|(?<![A-Za-z])wechat\\s*(?:id|no\\.?|number|#)?\\s*[:#：]?\\s*[A-Za-z0-9_-]{4,}"),
            Regex("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}"),
        )

        private fun containsAnyForeignScript(text: String): Boolean {
            val normalized = Normalizer.normalize(text, Normalizer.Form.NFKC)
            var i = 0
            while (i < normalized.length) {
                val cp = normalized.codePointAt(i)
                if (cp in 0x1F100..0x1F1FF) return true
                val script = Character.UnicodeScript.of(cp)
                if (script != Character.UnicodeScript.HAN &&
                    script != Character.UnicodeScript.COMMON &&
                    script != Character.UnicodeScript.INHERITED
                ) {
                    return true
                }
                i += Character.charCount(cp)
            }
            return false
        }

        fun containsForeignScript(text: String, allowChineseLandmarkCodes: Boolean = false): Boolean {
            val candidate = if (allowChineseLandmarkCodes && text.containsHan()) {
                ALLOWED_CHINESE_LANDMARK_TOKENS_RE.replace(text, "")
            } else {
                text
            }
            return containsAnyForeignScript(candidate)
        }

        private fun hasLoneSurrogate(text: String): Boolean {
            var i = 0
            while (i < text.length) {
                val ch = text[i]
                if (Character.isHighSurrogate(ch)) {
                    if (i + 1 >= text.length || !Character.isLowSurrogate(text[i + 1])) return true
                    i += 2
                } else if (Character.isLowSurrogate(ch)) {
                    return true
                } else {
                    i++
                }
            }
            return false
        }

        fun containsControlOrBidi(text: String): Boolean {
            if (hasLoneSurrogate(text)) return true
            var i = 0
            while (i < text.length) {
                val cp = text.codePointAt(i)
                if (cp != '\n'.code) {
                    val nonChar = cp in 0xFDD0..0xFDEF || (cp and 0xFFFE) == 0xFFFE
                    val invisibleFiller = cp == 0x3164 || cp == 0x115F || cp == 0x1160 || cp == 0xFFA0 ||
                        cp == 0x2800 || cp == 0x034F || cp == 0x17B4 || cp == 0x17B5
                    if (nonChar || invisibleFiller || cp == '<'.code || cp == '>'.code) return true
                    val type = Character.getType(cp).toByte()
                    if (type == Character.CONTROL ||
                        type == Character.FORMAT ||
                        type == Character.SURROGATE ||
                        type == Character.PRIVATE_USE ||
                        type == Character.LINE_SEPARATOR ||
                        type == Character.PARAGRAPH_SEPARATOR
                    ) {
                        return true
                    }
                }
                i += Character.charCount(cp)
            }
            return false
        }

        fun containsIdentityOrContactPii(text: String): Boolean {
            val normalized = ZERO_WIDTH_RE.replace(Normalizer.normalize(text, Normalizer.Form.NFKC), "")
            return IDENTITY_CONTACT_PII_PATTERNS.any { it.containsMatchIn(normalized) }
        }

        fun countGreetings(text: String): Int =
            countOccurrences(text, "您好") + countOccurrences(text, "你好")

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

        private fun resolveGreeting(
            greeting: String?,
            lead: String?,
            main: String,
            details: List<String>,
            note: String?,
        ): Triple<String?, String?, String> {
            val g = greeting?.trim()?.takeIf { it.isNotEmpty() }
            val l = lead?.trim()?.takeIf { it.isNotEmpty() }
            val m = main.trim()
            val bodyGreetings = (l?.let(::countGreetings) ?: 0) +
                countGreetings(m) +
                details.sumOf(::countGreetings) +
                (note?.let(::countGreetings) ?: 0)
            val resolvedGreeting = if (bodyGreetings > 0) null else g
            return Triple(resolvedGreeting, l, m)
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

        private fun cleanPureChinesePublicLine(
            raw: String?,
            allowChineseLandmarkCodes: Boolean = false,
        ): String? {
            if (raw.isNullOrBlank()) return null
            val scrubbed = PublicShowCardSanitizer.sanitizePublicText(raw) ?: return null
            if (containsControlOrBidi(scrubbed) ||
                containsForeignScript(scrubbed, allowChineseLandmarkCodes = allowChineseLandmarkCodes)
            ) {
                return null
            }
            return scrubbed.takeIf { it.containsHan() }
        }

        private fun classifyRejection(raw: String?, allowChineseLandmarkCodes: Boolean): BrightFaceRejectReason {
            if (raw.isNullOrBlank()) return BrightFaceRejectReason.INVALID_CONTENT
            if (containsControlOrBidi(raw)) return BrightFaceRejectReason.INVALID_CONTENT
            val scrubbed = PublicShowCardSanitizer.sanitizePublicText(raw)
                ?: return BrightFaceRejectReason.PII_DETECTED
            if (!scrubbed.containsHan() ||
                containsForeignScript(scrubbed, allowChineseLandmarkCodes = allowChineseLandmarkCodes)
            ) {
                return BrightFaceRejectReason.NON_CHINESE_UNSUPPORTED
            }
            return BrightFaceRejectReason.INVALID_CONTENT
        }

        fun buildDriverResult(
            destinationZh: String?,
            addressZh: String? = null,
            landmarkZh: String? = null,
            pickupNoteZh: String? = null,
        ): BrightFaceResult {
            val cleanDest = cleanPureChinesePublicLine(destinationZh, allowChineseLandmarkCodes = true)
                ?: return BrightFaceResult.Rejected(classifyRejection(destinationZh, allowChineseLandmarkCodes = true))
            val details = buildList {
                cleanPureChinesePublicLine(addressZh, allowChineseLandmarkCodes = true)
                    ?.takeIf { it != cleanDest }?.let(::add)
                cleanPureChinesePublicLine(landmarkZh, allowChineseLandmarkCodes = true)
                    ?.takeIf { it != cleanDest }?.let { add("地标：$it") }
                cleanPureChinesePublicLine(pickupNoteZh, allowChineseLandmarkCodes = true)
                    ?.let { add("提示：$it") }
            }
            val card = buildSafely(
                kind = BrightFaceKind.DRIVER,
                greetingZh = DRIVER_GREETING_ZH,
                leadZh = null,
                mainZh = cleanDest,
                detailsZh = details,
                noteZh = null,
            ) ?: return BrightFaceResult.Rejected(BrightFaceRejectReason.INVALID_CONTENT)
            return BrightFaceResult.Ready(card)
        }

        fun forDriver(
            destinationZh: String?,
            addressZh: String? = null,
            landmarkZh: String? = null,
            pickupNoteZh: String? = null,
        ): BrightFaceShowCard? =
            (buildDriverResult(destinationZh, addressZh, landmarkZh, pickupNoteZh) as? BrightFaceResult.Ready)?.card

        fun buildHotelResult(hotelNameZh: String?, addressZh: String? = null): BrightFaceResult {
            val cleanHotel = cleanPureChinesePublicLine(hotelNameZh, allowChineseLandmarkCodes = true)
                ?: return BrightFaceResult.Rejected(classifyRejection(hotelNameZh, allowChineseLandmarkCodes = true))
            val details = listOfNotNull(
                cleanPureChinesePublicLine(addressZh, allowChineseLandmarkCodes = true)?.takeIf { it != cleanHotel },
            )
            val card = buildSafely(
                kind = BrightFaceKind.HOTEL,
                greetingZh = HOTEL_GREETING_ZH,
                leadZh = null,
                mainZh = cleanHotel,
                detailsZh = details,
                noteZh = null,
            ) ?: return BrightFaceResult.Rejected(BrightFaceRejectReason.INVALID_CONTENT)
            return BrightFaceResult.Ready(card)
        }

        fun forHotel(hotelNameZh: String?, addressZh: String? = null): BrightFaceShowCard? =
            (buildHotelResult(hotelNameZh, addressZh) as? BrightFaceResult.Ready)?.card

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
            val clean = cleanPureChinesePublicLine(phraseZh, allowChineseLandmarkCodes = false) ?: return null
            return buildSafely(
                kind = BrightFaceKind.PHRASE,
                greetingZh = greetingZh,
                leadZh = null,
                mainZh = clean,
                detailsZh = emptyList(),
                noteZh = null,
            )
        }

        private fun cleanAllergyOrDietItem(raw: String): String? {
            val trimmed = raw.trim()
            if (trimmed.isEmpty() || containsControlOrBidi(trimmed)) return null
            val normalized = Normalizer.normalize(trimmed, Normalizer.Form.NFKC)
            if (containsIdentityOrContactPii(normalized)) return null
            if (!normalized.containsHan() || containsForeignScript(normalized, allowChineseLandmarkCodes = false)) return null
            return trimmed
        }

        fun forAllergy(
            allergenNamesZh: List<String>,
            dietRequestsZh: List<String> = emptyList(),
        ): BrightFaceShowCard? {
            val cleanAllergens = allergenNamesZh.mapNotNull(::cleanAllergyOrDietItem).distinct()
            val cleanDiet = dietRequestsZh.mapNotNull(::cleanAllergyOrDietItem).distinct()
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

        fun forMenuOrder(
            dishesZh: String,
            allergenNamesZh: List<String> = emptyList(),
            dietRequestsZh: List<String> = emptyList(),
        ): BrightFaceShowCard? {
            val rawDishLines = dishesZh.lines().map { it.trim() }.filter { it.isNotEmpty() }
            if (rawDishLines.isEmpty()) return null
            val dishLines = rawDishLines.map { cleanAllergyOrDietItem(it) ?: return null }
            val cleanAllergens = allergenNamesZh.mapNotNull(::cleanAllergyOrDietItem).distinct()
            val cleanDiet = dietRequestsZh.mapNotNull(::cleanAllergyOrDietItem).distinct()
            val details = buildList {
                if (cleanAllergens.isNotEmpty()) {
                    val names = cleanAllergens.joinToString("、")
                    add("我们这桌有人对${names}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
                }
                addAll(cleanDiet)
            }
            return buildSafely(
                kind = BrightFaceKind.MENU_ORDER,
                greetingZh = MENU_ORDER_GREETING_ZH,
                leadZh = null,
                mainZh = dishLines.joinToString("\n"),
                detailsZh = details,
                noteZh = MENU_ORDER_CROSS_CONTACT_ZH,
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
            val (g, l, m) = resolveGreeting(greetingZh, leadZh, mainZh, detailsZh, noteZh)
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
