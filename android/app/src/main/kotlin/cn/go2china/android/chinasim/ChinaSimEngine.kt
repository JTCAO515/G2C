package cn.go2china.android.chinasim

import cn.go2china.android.i18n.G2CLocale
import java.security.MessageDigest
import java.text.Normalizer
import java.util.Locale

enum class ChinaSimMode(val wireCode: String) {
    FULL_FIVE("full5"),
    QUICK_FOUR("quick4");

    val levels: List<ChinaSimLevel>
        get() = when (this) {
            FULL_FIVE -> listOf(
                ChinaSimLevel.PAY_SCAN,
                ChinaSimLevel.HSR_GATE,
                ChinaSimLevel.MENU_DECODE,
                ChinaSimLevel.RIDE_CODE,
                ChinaSimLevel.AIRPORT_NIA,
            )
            QUICK_FOUR -> listOf(
                ChinaSimLevel.PAY_SCAN,
                ChinaSimLevel.HSR_GATE,
                ChinaSimLevel.MENU_DECODE,
                ChinaSimLevel.RIDE_CODE,
            )
        }
}

enum class ChinaSimLevel(val id: String, val timeLimitSeconds: Int) {
    PAY_SCAN("pay_scan", 60),
    HSR_GATE("hsr_gate", 60),
    MENU_DECODE("menu_decode", 60),
    RIDE_CODE("ride_code", 45),
    AIRPORT_NIA("airport_nia", 45),
}

enum class PlatformColor { BLUE, YELLOW, GREEN, PURPLE, ORANGE }

enum class ChinaSimRank(val label: String, val topPercentile: Int) {
    S("S", 5),
    A("A", 18),
    B("B", 38),
}

enum class ChinaSimFeedbackKind { IDLE, INFO, SUCCESS, EASTER_EGG, MISTAKE }

enum class ChinaSimFeedbackCode {
    READY,
    PAY_28_PAID,
    PAY_CASH_NO_CHANGE,
    PAY_SPLIT_SAVED_FEE,
    PAY_240_FEE_TRAP,
    HSR_PASSPORT_GATE_OK,
    HSR_MAINLAND_ID_BLOCKED,
    HSR_CAR04_BOARDED,
    HSR_WRONG_COLOR_ZONE,
    MENU_LENS_REVEALED,
    MENU_TEA_FEE_REMOVED,
    MENU_TEA_FEE_RESTORED,
    MENU_USE_LENS_FIRST,
    MENU_PEANUT_TRAP,
    MENU_LARD_TRAP,
    MENU_TEA_FEE_STILL_CHECKED,
    MENU_SAFE_ORDER_READY,
    MENU_BRIGHTFACE_SHOWN,
    RIDE_TAIL4_MATCHED,
    RIDE_TAIL4_MISMATCH,
    RIDE_PLATE_VERIFIED,
    RIDE_PLATE_MISMATCH,
    NIA_OFFICIAL_FREE_OK,
    NIA_FAKE_PAID_PHISHING,
    NIA_TERMINAL_TOUT,
    TAX_CUSTOMS_VERIFIED,
    TAX_CLAWBACK_TRAP,
    TAX_CHECKED_BAG_TRAP,
}

object ChinaSimConstants {
    // Strictly pure Simplified Chinese BrightFace red line: zero Latin, Kana, Hangul, Cyrillic.
    const val BRIGHT_FACE_ALLERGY_ZH =
        "我有严重食物过敏，不能吃花生、花生油和猪油。请确认完全不含这些食材，谢谢！"
    const val BREAKFAST_VOICE_ZH = "收款二十八元，支付成功！"
    const val RIDE_PROMPT_VOICE_ZH = "您好，请问手机尾号是多少？"
    const val VIRTUAL_TAIL4 = "7392"
    const val VIRTUAL_PLATE_ZH = "沪A·D8829"
    const val VIRTUAL_CAR = "04"
    val CORRECT_PLATFORM_COLOR = PlatformColor.GREEN
    const val FEE_SAVED_RMB = 7.20
    const val DISCLAIMER_EN =
        "Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306."
}

sealed interface ChinaSimAction {
    data object PayConfirm28 : ChinaSimAction
    data object PayTryCash : ChinaSimAction
    data object PaySplit240 : ChinaSimAction
    data object PaySingle240 : ChinaSimAction
    data object HsrChooseMainlandIdLane : ChinaSimAction
    data object HsrChoosePassportLane : ChinaSimAction
    data class HsrChoosePlatformColor(val color: PlatformColor) : ChinaSimAction
    data object MenuActivateLens : ChinaSimAction
    data object MenuToggleTeaFee : ChinaSimAction
    data object MenuChoosePeanutDish : ChinaSimAction
    data object MenuChooseLardDish : ChinaSimAction
    data object MenuChooseSafeDish : ChinaSimAction
    data object MenuConfirmBrightFaceShown : ChinaSimAction
    data class RideChooseTail4(val digits: String) : ChinaSimAction
    data class RideChoosePlate(val plate: String) : ChinaSimAction
    data object NiaChooseOfficialFree : ChinaSimAction
    data object NiaChooseFakePaid49 : ChinaSimAction
    data object NiaChooseTerminalTout : ChinaSimAction
    data object TaxChooseCustomsBeforeBagDrop : ChinaSimAction
    data object TaxChooseSkipCustoms : ChinaSimAction
    data object TaxChoosePackCheckedFirst : ChinaSimAction
}

data class ChinaSimLevelRecord(
    val level: ChinaSimLevel,
    val completed: Boolean = false,
    val mistakes: Int = 0,
    val elapsedSeconds: Int = 0,
    val bonusUnlocked: Boolean = false,
)

data class ChinaSimState(
    val mode: ChinaSimMode = ChinaSimMode.FULL_FIVE,
    val levels: List<ChinaSimLevel> = mode.levels,
    val currentIndex: Int = 0,
    val subStep: Int = 0,
    val levelElapsedSeconds: Int = 0,
    val totalElapsedSeconds: Int = 0,
    val mistakes: Int = 0,
    val score: Int = 0,
    val splitFeeSavedRmb: Double = 0.0,
    val menuLensActive: Boolean = false,
    val menuTeaFeeRemoved: Boolean = false,
    val menuBrightFaceShown: Boolean = false,
    val feedbackKind: ChinaSimFeedbackKind = ChinaSimFeedbackKind.IDLE,
    val feedbackCode: ChinaSimFeedbackCode = ChinaSimFeedbackCode.READY,
    val voiceSubtitleZh: String? = null,
    val isCompleted: Boolean = false,
    val records: Map<ChinaSimLevel, ChinaSimLevelRecord> = ChinaSimLevel.entries.associateWith {
        ChinaSimLevelRecord(it)
    },
) {
    val currentLevel: ChinaSimLevel?
        get() = if (!isCompleted && currentIndex in levels.indices) levels[currentIndex] else null

    val clearedCount: Int
        get() = levels.count { records[it]?.completed == true }

    val rank: ChinaSimRank
        get() {
            val fastLimit = if (mode == ChinaSimMode.QUICK_FOUR) 110 else 145
            return when {
                mistakes == 0 && totalElapsedSeconds <= fastLimit -> ChinaSimRank.S
                mistakes <= 2 -> ChinaSimRank.A
                else -> ChinaSimRank.B
            }
        }

    val weakestLevel: ChinaSimLevel?
        get() = levels
            .filter { (records[it]?.mistakes ?: 0) > 0 }
            .maxByOrNull { records[it]?.mistakes ?: 0 }
}

/** Pure offline 5-level state machine for China Sim ($0 LLM, zero network, zero PII). */
object ChinaSimEngine {
    fun start(mode: ChinaSimMode = ChinaSimMode.FULL_FIVE): ChinaSimState = ChinaSimState(mode = mode)

    fun advanceClock(state: ChinaSimState, seconds: Int = 1): ChinaSimState {
        if (state.isCompleted || seconds <= 0) return state
        val active = state.currentLevel ?: return state
        val rec = state.records.getValue(active)
        val nextLevelElapsed = (state.levelElapsedSeconds + seconds).coerceAtMost(active.timeLimitSeconds)
        return state.copy(
            levelElapsedSeconds = nextLevelElapsed,
            totalElapsedSeconds = state.totalElapsedSeconds + seconds,
            records = state.records + (active to rec.copy(elapsedSeconds = rec.elapsedSeconds + seconds)),
        )
    }

    fun apply(action: ChinaSimAction, state: ChinaSimState): ChinaSimState {
        if (state.isCompleted) return state
        return when (state.currentLevel ?: return state) {
            ChinaSimLevel.PAY_SCAN -> handleLevel1(action, state)
            ChinaSimLevel.HSR_GATE -> handleLevel2(action, state)
            ChinaSimLevel.MENU_DECODE -> handleLevel3(action, state)
            ChinaSimLevel.RIDE_CODE -> handleLevel4(action, state)
            ChinaSimLevel.AIRPORT_NIA -> handleLevel5(action, state)
        }
    }

    private fun mistake(
        state: ChinaSimState,
        level: ChinaSimLevel,
        code: ChinaSimFeedbackCode,
    ): ChinaSimState {
        val rec = state.records.getValue(level)
        return state.copy(
            mistakes = state.mistakes + 1,
            score = (state.score - 25).coerceAtLeast(0),
            feedbackKind = ChinaSimFeedbackKind.MISTAKE,
            feedbackCode = code,
            records = state.records + (level to rec.copy(mistakes = rec.mistakes + 1)),
        )
    }

    private fun finishLevel(
        state: ChinaSimState,
        level: ChinaSimLevel,
        kind: ChinaSimFeedbackKind,
        code: ChinaSimFeedbackCode,
        bonus: Boolean = false,
        voiceZh: String? = null,
        extra: (ChinaSimState) -> ChinaSimState = { it },
    ): ChinaSimState {
        val remaining = (level.timeLimitSeconds - state.levelElapsedSeconds.coerceAtMost(level.timeLimitSeconds))
            .coerceAtLeast(0)
        val timeBonus = (remaining * 2).coerceAtLeast(10)
        val rec = state.records.getValue(level)
        val nextIdx = state.currentIndex + 1
        val done = nextIdx >= state.levels.size
        val updated = state.copy(
            currentIndex = nextIdx,
            subStep = 0,
            levelElapsedSeconds = 0,
            score = state.score + 200 + timeBonus + if (bonus) 50 else 0,
            feedbackKind = kind,
            feedbackCode = code,
            voiceSubtitleZh = voiceZh ?: state.voiceSubtitleZh,
            isCompleted = done,
            records = state.records + (
                level to rec.copy(completed = true, bonusUnlocked = rec.bonusUnlocked || bonus)
            ),
        )
        return extra(updated)
    }

    private fun handleLevel1(action: ChinaSimAction, state: ChinaSimState): ChinaSimState {
        if (state.subStep == 0) {
            return when (action) {
                ChinaSimAction.PayConfirm28 -> state.copy(
                    subStep = 1,
                    score = state.score + 80,
                    feedbackKind = ChinaSimFeedbackKind.SUCCESS,
                    feedbackCode = ChinaSimFeedbackCode.PAY_28_PAID,
                    voiceSubtitleZh = ChinaSimConstants.BREAKFAST_VOICE_ZH,
                )
                ChinaSimAction.PayTryCash -> mistake(state, ChinaSimLevel.PAY_SCAN, ChinaSimFeedbackCode.PAY_CASH_NO_CHANGE)
                else -> state
            }
        }
        return when (action) {
            ChinaSimAction.PaySplit240 -> finishLevel(
                state = state,
                level = ChinaSimLevel.PAY_SCAN,
                kind = ChinaSimFeedbackKind.EASTER_EGG,
                code = ChinaSimFeedbackCode.PAY_SPLIT_SAVED_FEE,
                bonus = true,
                voiceZh = "已分两笔各120元支付，省下7.20元手续费！",
            ) { it.copy(splitFeeSavedRmb = ChinaSimConstants.FEE_SAVED_RMB) }
            ChinaSimAction.PaySingle240 -> mistake(state, ChinaSimLevel.PAY_SCAN, ChinaSimFeedbackCode.PAY_240_FEE_TRAP)
            else -> state
        }
    }

    private fun handleLevel2(action: ChinaSimAction, state: ChinaSimState): ChinaSimState {
        if (state.subStep == 0) {
            return when (action) {
                ChinaSimAction.HsrChoosePassportLane -> state.copy(
                    subStep = 1,
                    score = state.score + 80,
                    feedbackKind = ChinaSimFeedbackKind.SUCCESS,
                    feedbackCode = ChinaSimFeedbackCode.HSR_PASSPORT_GATE_OK,
                    voiceSubtitleZh = "外籍护照核对通过，请按绿色地标前往04号车厢。",
                )
                ChinaSimAction.HsrChooseMainlandIdLane ->
                    mistake(state, ChinaSimLevel.HSR_GATE, ChinaSimFeedbackCode.HSR_MAINLAND_ID_BLOCKED)
                else -> state
            }
        }
        if (action is ChinaSimAction.HsrChoosePlatformColor) {
            return if (action.color == ChinaSimConstants.CORRECT_PLATFORM_COLOR) {
                finishLevel(
                    state = state,
                    level = ChinaSimLevel.HSR_GATE,
                    kind = ChinaSimFeedbackKind.SUCCESS,
                    code = ChinaSimFeedbackCode.HSR_CAR04_BOARDED,
                    voiceZh = "04号车厢绿色地标核对完成，顺利登车！",
                )
            } else {
                mistake(state, ChinaSimLevel.HSR_GATE, ChinaSimFeedbackCode.HSR_WRONG_COLOR_ZONE)
            }
        }
        return state
    }

    private fun handleLevel3(action: ChinaSimAction, state: ChinaSimState): ChinaSimState = when (action) {
        ChinaSimAction.MenuActivateLens -> state.copy(
            menuLensActive = true,
            feedbackKind = ChinaSimFeedbackKind.INFO,
            feedbackCode = ChinaSimFeedbackCode.MENU_LENS_REVEALED,
        )
        ChinaSimAction.MenuToggleTeaFee -> {
            val nextRemoved = !state.menuTeaFeeRemoved
            state.copy(
                menuTeaFeeRemoved = nextRemoved,
                feedbackKind = ChinaSimFeedbackKind.INFO,
                feedbackCode = if (nextRemoved) {
                    ChinaSimFeedbackCode.MENU_TEA_FEE_REMOVED
                } else {
                    ChinaSimFeedbackCode.MENU_TEA_FEE_RESTORED
                },
            )
        }
        ChinaSimAction.MenuChoosePeanutDish -> when {
            state.subStep != 0 -> state
            !state.menuLensActive -> mistake(state, ChinaSimLevel.MENU_DECODE, ChinaSimFeedbackCode.MENU_USE_LENS_FIRST)
            else -> mistake(state, ChinaSimLevel.MENU_DECODE, ChinaSimFeedbackCode.MENU_PEANUT_TRAP)
        }
        ChinaSimAction.MenuChooseLardDish -> when {
            state.subStep != 0 -> state
            !state.menuLensActive -> mistake(state, ChinaSimLevel.MENU_DECODE, ChinaSimFeedbackCode.MENU_USE_LENS_FIRST)
            else -> mistake(state, ChinaSimLevel.MENU_DECODE, ChinaSimFeedbackCode.MENU_LARD_TRAP)
        }
        ChinaSimAction.MenuChooseSafeDish -> when {
            state.subStep != 0 -> state
            !state.menuLensActive -> mistake(state, ChinaSimLevel.MENU_DECODE, ChinaSimFeedbackCode.MENU_USE_LENS_FIRST)
            !state.menuTeaFeeRemoved ->
                mistake(state, ChinaSimLevel.MENU_DECODE, ChinaSimFeedbackCode.MENU_TEA_FEE_STILL_CHECKED)
            else -> state.copy(
                subStep = 1,
                score = state.score + 90,
                feedbackKind = ChinaSimFeedbackKind.SUCCESS,
                feedbackCode = ChinaSimFeedbackCode.MENU_SAFE_ORDER_READY,
                voiceSubtitleZh = null,
            )
        }
        ChinaSimAction.MenuConfirmBrightFaceShown -> if (state.subStep == 1) {
            finishLevel(
                state = state,
                level = ChinaSimLevel.MENU_DECODE,
                kind = ChinaSimFeedbackKind.SUCCESS,
                code = ChinaSimFeedbackCode.MENU_BRIGHTFACE_SHOWN,
            ) { it.copy(menuBrightFaceShown = true) }
        } else {
            state
        }
        else -> state
    }

    private fun handleLevel4(action: ChinaSimAction, state: ChinaSimState): ChinaSimState {
        if (state.subStep == 0 && action is ChinaSimAction.RideChooseTail4) {
            return if (action.digits == ChinaSimConstants.VIRTUAL_TAIL4) {
                state.copy(
                    subStep = 1,
                    score = state.score + 80,
                    feedbackKind = ChinaSimFeedbackKind.SUCCESS,
                    feedbackCode = ChinaSimFeedbackCode.RIDE_TAIL4_MATCHED,
                    voiceSubtitleZh = "尾号7392核对正确，请核对车牌后上车。",
                )
            } else {
                mistake(state, ChinaSimLevel.RIDE_CODE, ChinaSimFeedbackCode.RIDE_TAIL4_MISMATCH)
            }
        }
        if (state.subStep == 1 && action is ChinaSimAction.RideChoosePlate) {
            return if (action.plate == ChinaSimConstants.VIRTUAL_PLATE_ZH) {
                finishLevel(
                    state = state,
                    level = ChinaSimLevel.RIDE_CODE,
                    kind = ChinaSimFeedbackKind.SUCCESS,
                    code = ChinaSimFeedbackCode.RIDE_PLATE_VERIFIED,
                    voiceZh = "已核对沪A·D8829，系好安全带出发！",
                )
            } else {
                mistake(state, ChinaSimLevel.RIDE_CODE, ChinaSimFeedbackCode.RIDE_PLATE_MISMATCH)
            }
        }
        return state
    }

    private fun handleLevel5(action: ChinaSimAction, state: ChinaSimState): ChinaSimState {
        if (state.subStep == 0) {
            return when (action) {
                ChinaSimAction.NiaChooseOfficialFree -> state.copy(
                    subStep = 1,
                    score = state.score + 85,
                    feedbackKind = ChinaSimFeedbackKind.SUCCESS,
                    feedbackCode = ChinaSimFeedbackCode.NIA_OFFICIAL_FREE_OK,
                    voiceSubtitleZh = "官方免费入境卡核对完成，前往退税海关查验。",
                )
                ChinaSimAction.NiaChooseFakePaid49 ->
                    mistake(state, ChinaSimLevel.AIRPORT_NIA, ChinaSimFeedbackCode.NIA_FAKE_PAID_PHISHING)
                ChinaSimAction.NiaChooseTerminalTout ->
                    mistake(state, ChinaSimLevel.AIRPORT_NIA, ChinaSimFeedbackCode.NIA_TERMINAL_TOUT)
                else -> state
            }
        }
        return when (action) {
            ChinaSimAction.TaxChooseCustomsBeforeBagDrop -> finishLevel(
                state = state,
                level = ChinaSimLevel.AIRPORT_NIA,
                kind = ChinaSimFeedbackKind.SUCCESS,
                code = ChinaSimFeedbackCode.TAX_CUSTOMS_VERIFIED,
                voiceZh = "离境海关核销完成，信用卡预授权已释放！",
            )
            ChinaSimAction.TaxChooseSkipCustoms ->
                mistake(state, ChinaSimLevel.AIRPORT_NIA, ChinaSimFeedbackCode.TAX_CLAWBACK_TRAP)
            ChinaSimAction.TaxChoosePackCheckedFirst ->
                mistake(state, ChinaSimLevel.AIRPORT_NIA, ChinaSimFeedbackCode.TAX_CHECKED_BAG_TRAP)
            else -> state
        }
    }
}

data class SanitizedStampIdentity(
    val nickname: String,
    val departureCity: String,
    val piiBlocked: Boolean,
)

object ChinaSimSanitizer {
    private val emailRe = Regex("(?:[A-Z0-9._%+-]+@[A-Z0-9.-]*)|(?:@[A-Z0-9.-]+\\.[A-Z]{2,})", RegexOption.IGNORE_CASE)
    private val phoneOrCardRe = Regex("(?:\\+?\\d(?:[\\s.\\-–—−_()·•/]*\\d){6,})")
    private val passportRe = Regex("\\b[A-Z]{1,2}[\\s.\\-–—]?\\d{6,9}\\b|护照|passport|身份证|居民证", RegexOption.IGNORE_CASE)
    private val roomRe = Regex("\\b(?:room|rm|suite|apt|unit)\\s*#?\\s*\\d{2,5}\\b|房号|房间\\s*\\d+", RegexOption.IGNORE_CASE)
    private val wechatRe = Regex(
        "\\bwxid_[A-Z0-9_-]{3,}\\b|\\b(?:wechat|vx|weixin)\\s*[:#\\-]?\\s*[A-Z0-9_.\\-]{3,}|(?:v信|微信(?:号)?)\\s*[:#\\-]?\\s*[A-Z0-9_.\\-]{2,}|v信|微信号",
        RegexOption.IGNORE_CASE,
    )
    private val urlRe = Regex("https?://|www\\.", RegexOption.IGNORE_CASE)

    private fun normalizeForPiiCheck(raw: String): String {
        val nfkc = Normalizer.normalize(raw, Normalizer.Form.NFKC)
        val sb = StringBuilder(nfkc.length)
        var idx = 0
        while (idx < nfkc.length) {
            val cp = nfkc.codePointAt(idx)
            idx += Character.charCount(cp)
            if (Character.getType(cp) == Character.FORMAT.toInt() || cp == 0x00AD) continue
            when (cp) {
                in 0x2010..0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D -> sb.append('-')
                0x00B7, 0x2022, 0x2024, 0x2027, 0x3002, 0xFF0E -> sb.append('.')
                else -> sb.appendCodePoint(cp)
            }
        }
        return sb.toString().trim().replace(Regex("\\s+"), " ")
    }

    fun containsPii(raw: String): Boolean {
        val normalized = normalizeForPiiCheck(raw)
        if (normalized.isEmpty()) return false
        val digitCount = normalized.count { it in '0'..'9' }
        if (digitCount >= 7) return true
        return emailRe.containsMatchIn(normalized) ||
            phoneOrCardRe.containsMatchIn(normalized) ||
            passportRe.containsMatchIn(normalized) ||
            roomRe.containsMatchIn(normalized) ||
            wechatRe.containsMatchIn(normalized) ||
            urlRe.containsMatchIn(normalized)
    }

    fun sanitize(
        rawNickname: String,
        rawCity: String,
        defaultNickname: String = "Explorer",
        defaultCity: String = "Shanghai",
    ): SanitizedStampIdentity {
        // CRITICAL: Detect PII on the FULL untruncated string BEFORE code-point truncation.
        val nickBlocked = rawNickname.isNotBlank() && containsPii(rawNickname)
        val cityBlocked = rawCity.isNotBlank() && containsPii(rawCity)
        val cleanNick = if (nickBlocked) "" else clampCodePoints(rawNickname, 18)
        val cleanCity = if (cityBlocked) "" else clampCodePoints(rawCity, 24)
        return SanitizedStampIdentity(
            nickname = cleanNick.ifEmpty { defaultNickname },
            departureCity = cleanCity.ifEmpty { defaultCity },
            piiBlocked = nickBlocked || cityBlocked,
        )
    }

    private fun clampCodePoints(raw: String, maxCodePoints: Int): String {
        val filtered = StringBuilder(raw.length)
        var idx = 0
        while (idx < raw.length) {
            val cp = raw.codePointAt(idx)
            idx += Character.charCount(cp)
            // Drop unpaired surrogates, format chars (\p{Cf}), soft hyphen, XML-illegal controls & HTML/XML metachars
            if (cp in 0xD800..0xDFFF) continue
            if (Character.getType(cp) == Character.FORMAT.toInt() || cp == 0x00AD) continue
            if (cp < 0x20 || cp == 0x7F || cp in 0x80..0x9F) continue
            if (cp == '<'.code || cp == '>'.code || cp == '"'.code || cp == '\''.code || cp == '`'.code || cp == '\\'.code) {
                continue
            }
            filtered.appendCodePoint(cp)
        }
        val collapsed = filtered.toString().trim().replace(Regex("\\s+"), " ")
        val out = StringBuilder()
        var count = 0
        var cIdx = 0
        while (cIdx < collapsed.length && count < maxCodePoints) {
            val cp = collapsed.codePointAt(cIdx)
            cIdx += Character.charCount(cp)
            out.appendCodePoint(cp)
            count += 1
        }
        return out.toString()
    }
}

data class ChinaSimStampSummary(
    val mode: ChinaSimMode,
    val locale: G2CLocale,
    val rank: ChinaSimRank,
    val clearedLevels: Int,
    val totalLevels: Int,
    val totalElapsedSeconds: Int,
    val score: Int,
    val feeSavedRmb: Double,
    val nickname: String,
    val departureCity: String,
    val piiBlocked: Boolean,
    val anonymousRef: String,
    val universalLinkUrl: String,
) {
    val formattedDuration: String
        get() {
            val mins = totalElapsedSeconds / 60
            val secs = totalElapsedSeconds % 60
            return "${mins}m ${if (secs < 10) "0" else ""}${secs}s"
        }

    companion object {
        fun make(
            state: ChinaSimState,
            locale: G2CLocale,
            rawNickname: String = "",
            rawCity: String = "",
        ): ChinaSimStampSummary {
            val id = ChinaSimSanitizer.sanitize(rawNickname, rawCity)
            val safeSeconds = state.totalElapsedSeconds.coerceIn(1, 999)
            val seed = "g2c.sim.android.v1:${locale.code}:${state.mode.wireCode}:${state.rank.label}:$safeSeconds:${state.score}"
            val digest = MessageDigest.getInstance("SHA-256").digest(seed.encodeToByteArray())
            val anonRef = digest.joinToString("") { "%02x".format(Locale.US, it) }.take(10)
            val link = "https://go2china.space/r/sim?l=${locale.code}&m=${state.mode.wireCode}&r=${state.rank.label}&s=$safeSeconds&ref=$anonRef"
            return ChinaSimStampSummary(
                mode = state.mode,
                locale = locale,
                rank = state.rank,
                clearedLevels = state.clearedCount,
                totalLevels = state.levels.size,
                totalElapsedSeconds = safeSeconds,
                score = state.score,
                feeSavedRmb = state.splitFeeSavedRmb,
                nickname = id.nickname,
                departureCity = id.departureCity,
                piiBlocked = id.piiBlocked,
                anonymousRef = anonRef,
                universalLinkUrl = link,
            )
        }
    }
}
