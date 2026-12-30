package cn.go2china.android.i18n

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

class LocalizationCompletenessTest {
    private val expectedLocales = listOf(
        "en" to "values/strings.xml",
        "zh" to "values-zh/strings.xml",
        "zh-rCN" to "values-zh-rCN/strings.xml",
        "ja" to "values-ja/strings.xml",
        "ko" to "values-ko/strings.xml",
        "fr" to "values-fr/strings.xml",
        "es" to "values-es/strings.xml",
        "ru" to "values-ru/strings.xml",
        "de" to "values-de/strings.xml",
    )

    private val extraForbiddenTerms = listOf(
        "unlimited",
        "无限",
        "无限制",
        "假货",
        "保证正品",
        "anthropic",
    )

    private fun resDir(): File {
        val candidates = listOf(
            File("src/main/res"),
            File("app/src/main/res"),
            File("android/app/src/main/res"),
        )
        return candidates.firstOrNull { it.isDirectory }
            ?: error("Could not locate Android res directory from ${File(".").absolutePath}")
    }

    private fun parseStringsXml(file: File): LinkedHashMap<String, String> {
        assertTrue("Missing localization resource: ${file.path}", file.isFile)
        val rawXml = file.readText(Charsets.UTF_8)
        // Android AAPT2 rejects unescaped straight apostrophes inside <string> text nodes.
        val stringTagRe = Regex("""<string\s+name="([^"]+)">(.*?)</string>""", RegexOption.DOT_MATCHES_ALL)
        for (m in stringTagRe.findAll(rawXml)) {
            val key = m.groupValues[1]
            val body = m.groupValues[2]
            assertFalse(
                "Unescaped apostrophe in ${file.path} key '$key': $body",
                Regex("""(?<!\\)'""").containsMatchIn(body),
            )
        }
        val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file)
        val nodes = doc.getElementsByTagName("string")
        val map = linkedMapOf<String, String>()
        for (i in 0 until nodes.length) {
            val node = nodes.item(i)
            val name = node.attributes.getNamedItem("name")?.nodeValue
                ?: error("Missing name attribute in ${file.path}")
            val value = node.textContent.orEmpty()
            assertFalse("Duplicate string key '$name' in ${file.path}", name in map)
            assertTrue("Blank value for '$name' in ${file.path}", value.isNotBlank())
            map[name] = value
        }
        return map
    }

    private fun placeholders(value: String): List<String> =
        Regex("%[0-9]+\\$[sd]").findAll(value).map { it.value }.toList()

    @Test
    fun all8LanguageResourcesHaveCompleteKeyParityPlaceholdersAndCompliance() {
        val root = resDir()
        val parsed = expectedLocales.associate { (code, relPath) ->
            code to parseStringsXml(File(root, relPath))
        }
        val baseEn = parsed.getValue("en")
        assertTrue("Expected at least 70 localized string keys", baseEn.size >= 70)

        // values-zh and values-zh-rCN must stay 100% synchronized.
        assertEquals("values-zh and values-zh-rCN drift detected", parsed.getValue("zh"), parsed.getValue("zh-rCN"))

        val mustTranslateKeys = listOf(
            "trip_plan_e_now", "trip_plan_e_full_plan", "tab_trips", "tab_toolkit",
            "esim_title", "emergency_title", "ai_report_reply", "account_delete_entry",
            "blocks1_trip_schedule_title", "blocks1_trip_diff_review",
            "blocks1_official_zero_commission_note", "blocks1_official_open_channel",
            "brightface_show_fullscreen", "emergency_120_label",
            "emergency_12367_non_emergency_note", "allergy_cross_contamination_title",
            "non_clinical_disclaimer_title", "trip_pass_title",
            "trip_pass_policy_notice", "esim_real_world_exemption_note",
            "settings_title", "settings_language", "settings_appearance",
            "settings_privacy_permissions", "settings_select_language",
            "account_delete_web_cta", "account_delete_summary",
            "lio_ask_placeholder", "lio_send_button", "lio_offline_notice",
            "lio_answer_cards", "lio_reply_status", "nav_back",
            "nav_local_support", "action_skip", "esim_airport_sim_heading",
        )
        val allForbidden = G2CCopy.FORBIDDEN_COMPLIANCE_TERMS + extraForbiddenTerms

        for ((code, strings) in parsed) {
            assertEquals("Key parity mismatch in locale '$code'", baseEn.keys, strings.keys)
            for ((key, value) in strings) {
                assertEquals(
                    "Placeholder mismatch for '$key' in locale '$code'",
                    placeholders(baseEn.getValue(key)),
                    placeholders(value),
                )
                val lowered = value.lowercase()
                for (forbidden in allForbidden) {
                    assertFalse(
                        "Forbidden term '$forbidden' leaked in locale '$code' key '$key'",
                        forbidden in lowered,
                    )
                }
            }
            if (code != "en") {
                for (key in mustTranslateKeys) {
                    assertNotEquals(
                        "Key '$key' was left untranslated in locale '$code'",
                        baseEn.getValue(key),
                        strings.getValue(key),
                    )
                }
            }
        }
    }

    @Test
    fun runtime8LocaleCatalogCoversEmergencyCodesAndLegacyWireFallback() {
        assertEquals(listOf("en", "zh", "ja", "ko", "fr", "es", "ru", "de"), G2CLocale.ALL_CODES)
        assertEquals("en", G2CLocale.DE.toLegacyWireLocale())
        assertEquals("ko", G2CLocale.KO.toLegacyWireLocale())
        assertEquals(G2CLocale.ZH, G2CLocale.normalize("zh-Hans-CN"))
        assertEquals(G2CLocale.EN, G2CLocale.normalize("unknown-XX"))

        for (locale in G2CLocale.entries) {
            val numbers = G2CCopy.emergencyNumbers(locale)
            assertEquals(listOf("110", "120", "119", "122", "12308", "12367"), numbers.map { it.number })
            assertTrue(G2CCopy.cityLabel("CN_110000", locale).isNotBlank())
            assertTrue(G2CCopy.aiDisclaimer(locale).isNotBlank())
            assertTrue(G2CCopy.allergyCrossContaminationBanner(locale).isNotBlank())
            assertTrue(G2CCopy.nonClinicalDisclaimerBanner(locale).isNotBlank())
            assertTrue(G2CCopy.officialZeroCommissionNote(locale).isNotBlank())
            assertTrue(G2CCopy.tripPassPolicyNotice(locale).isNotBlank())
            val phase2Copy = listOf(
                G2CCopy.settingsTitle(locale),
                G2CCopy.settingsLanguageLabel(locale),
                G2CCopy.settingsPrivacyPermissions(locale),
                G2CCopy.settingsDeleteAccountEntry(locale),
                G2CCopy.accountDeletionSummary(locale),
                G2CCopy.accountDeletionOpenWeb(locale),
                G2CCopy.privacyPermanentDeletionNote(locale),
                G2CCopy.esimInfoModeBadge(locale),
                G2CCopy.esimPreflightHeading(locale),
                G2CCopy.esimAirportSimHeading(locale),
                G2CCopy.esimLpaInvalid(locale),
                G2CCopy.lioAskPlaceholder(locale),
                G2CCopy.lioSendButton(locale),
                G2CCopy.lioOfflineNotice(locale),
                G2CCopy.mePrivacyMemory(locale),
                G2CCopy.meSignOut(locale),
                G2CCopy.appLinkPlanPrompt("CN_110000", locale),
                G2CCopy.sharedTripBanner("beijing-5d", locale),
            )
            val allForbidden = G2CCopy.FORBIDDEN_COMPLIANCE_TERMS + extraForbiddenTerms
            for (text in phase2Copy) {
                assertTrue("Blank Phase 2 copy in $locale", text.isNotBlank())
                val lowered = text.lowercase()
                for (forbidden in allForbidden) {
                    assertFalse("Forbidden term '$forbidden' in Phase 2 copy ($locale): $text", forbidden in lowered)
                }
            }
        }
    }
}
