package cn.go2china.android.i18n

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

class LocalizationCompletenessTest {
    private val expectedLocales = listOf(
        "en" to "values/strings.xml",
        "zh" to "values-zh/strings.xml",
        "ja" to "values-ja/strings.xml",
        "ko" to "values-ko/strings.xml",
        "fr" to "values-fr/strings.xml",
        "es" to "values-es/strings.xml",
        "ru" to "values-ru/strings.xml",
        "de" to "values-de/strings.xml",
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
        assertTrue("Expected at least 35 localized string keys", baseEn.size >= 35)

        val mustTranslateKeys = listOf(
            "trip_plan_e_now", "trip_plan_e_full_plan", "tab_trips", "tab_toolkit",
            "esim_title", "emergency_title", "ai_report_reply", "account_delete_entry",
        )

        for ((code, strings) in parsed) {
            assertEquals("Key parity mismatch in locale '$code'", baseEn.keys, strings.keys)
            for ((key, value) in strings) {
                assertEquals(
                    "Placeholder mismatch for '$key' in locale '$code'",
                    placeholders(baseEn.getValue(key)),
                    placeholders(value),
                )
                val lowered = value.lowercase()
                for (forbidden in G2CCopy.FORBIDDEN_COMPLIANCE_TERMS) {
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
        }
    }
}
