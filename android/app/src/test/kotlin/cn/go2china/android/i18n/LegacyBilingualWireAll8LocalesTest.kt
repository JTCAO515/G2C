package cn.go2china.android.i18n

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.lio.LioChat
import cn.go2china.android.hk.lio.LioPage
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.hk.tools.Field
import cn.go2china.android.hk.tools.Form
import cn.go2china.android.hk.tools.Tool
import cn.go2china.android.hk.trips.Edition
import cn.go2china.android.hk.trips.Kind
import cn.go2china.android.hk.trips.SavedTrip
import cn.go2china.android.hk.trips.TripJournal
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.reminders
import cn.go2china.android.journey.Revision
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.Instant

/**
 * P0-1 regression suite: ensures all 8 app locales (`en`, `zh`, `ja`, `ko`, `fr`, `es`, `ru`, `de`)
 * cleanly map through `G2CLocale.normalize(language).toLegacyBilingualWire()` (`ZH -> "zh"`,
 * all other 7 locales -> `"en"`) across legacy bilingual HK wire boundaries without throwing
 * `IllegalArgumentException` or blocking cold-start users on non-en/zh devices.
 */
class LegacyBilingualWireAll8LocalesTest {
    private val all8Locales = listOf("en", "zh", "ja", "ko", "fr", "es", "ru", "de")

    @Test
    fun legacyBilingualMappingMapsOnlyZhToZhAndOther7ToEn() {
        for (code in all8Locales) {
            val expected = if (code == "zh") "zh" else "en"
            assertEquals("Unexpected legacy wire mapping for $code", expected, G2CLocale.normalize(code).toLegacyBilingualWire())
        }
        assertEquals("zh", G2CLocale.normalize("zh-Hans-CN").toLegacyBilingualWire())
        assertEquals("en", G2CLocale.normalize("ja-JP").toLegacyBilingualWire())
        assertEquals("en", G2CLocale.normalize("pt-BR").toLegacyBilingualWire())
    }

    @Test
    fun lioSendAndLioChatAcceptAll8LocalesOnLegacyWire() {
        val chatId = "lio-dialogue-" + "a".repeat(32)
        for (code in all8Locales) {
            val expectedWire = if (code == "zh") "zh" else "en"
            val send = LioSend.create("msg-$code", "Hello Beijing", code)
            val json = JsonParser.parseString(send.bytes.decodeToString()).asJsonObject
            assertEquals("LioSend wire locale mismatch for $code", expectedWire, json.get("locale").asString)

            val dir: File = Files.createTempDirectory("lio-8lang-$code").toFile()
            try {
                val seen = mutableListOf<HkRequest>()
                val client = object : HkClient {
                    override val scope = "scope-$code"
                    override fun isCurrent() = true
                    override fun execute(request: HkRequest): HkResponse {
                        seen += request
                        return if (request.method == "POST") {
                            val reqJson = JsonParser.parseString(request.body!!.decodeToString()).asJsonObject
                            val mid = reqJson.get("message_id").asString
                            assertEquals(expectedWire, reqJson.get("locale").asString)
                            HkResponse(200, """{"version":"LIO-message-receipt.4","message_id":"$mid","conversation_id":"$chatId"}""".toByteArray())
                        } else {
                            val postJson = JsonParser.parseString(seen.first().body!!.decodeToString()).asJsonObject
                            val mid = postJson.get("message_id").asString
                            HkResponse(
                                200,
                                """{"version":"LIO-timeline.4","conversation_id":"$chatId","next_before":null,"messages":[{"message_id":"$mid","text":"Hello Beijing","status":"completed","answer":"Hi","activity":null,"failure":null,"sources":[],"memory":null,"trip":null,"segments":[],"question_groups":[],"profile":[],"notices":[],"exits":[],"progress":null}]}""".toByteArray(),
                            )
                        }
                    }
                }
                val chat = LioChat(client, dir)
                val view = chat.send("Hello Beijing", code, LioPage(chatId, emptyList(), null, client))
                assertEquals("LioChat.send failed for locale $code", LioChat.Notice.Ready, view.notice)
            } finally {
                dir.deleteRecursively()
            }
        }
    }

    @Test
    fun toolFormAcceptsAll8LocalesAndNormalizesSourceLanguage() {
        for (code in all8Locales) {
            val expectedWire = if (code == "zh") "zh" else "en"
            val form = Form(
                Tool.Translate,
                code,
                mapOf(Field.Source to code, Field.Words to "Hello"),
            )
            assertEquals(expectedWire, form.language)
            val spec = form.spec()
            assertEquals(expectedWire, spec.fields.get("source_lang").asString)
            assertEquals(if (expectedWire == "zh") "en" else "zh", spec.fields.get("target_lang").asString)
        }
    }

    @Test
    fun savedTripsRemindersAcceptAll8LocalesWithoutThrowing() {
        for (code in all8Locales) {
            val expectedWire = if (code == "zh") "zh" else "en"
            val seenPaths = mutableListOf<String>()
            val client = object : HkClient {
                override val scope = "scope-rem-$code"
                override fun isCurrent() = true
                override fun execute(request: HkRequest): HkResponse {
                    seenPaths += request.path
                    val reply = """
                        {
                          "version":"TRIP-REMINDERS.2",
                          "trip_id":"trip-1",
                          "trip_version":1,
                          "triggers":[
                            {
                              "version":"REMINDER-TRIGGER.1",
                              "kind":"closed_day",
                              "day":"2026-12-29",
                              "dedupe_key":"closed_day:stop-1:2026-12-29",
                              "level":"notify",
                              "subject":{"trip_id":"trip-1","item_id":"item-1","key":"stop-1"},
                              "fire_at":"2026-12-29T08:00:00+08:00",
                              "expires_at":"2026-12-29T23:00:00+08:00",
                              "text":{"language":"$expectedWire","by":"template","title":"Notice","body":"Check hours"},
                              "proposal":["dismiss"]
                            }
                          ]
                        }
                    """.trimIndent()
                    return HkResponse(200, reply.toByteArray())
                }
            }
            val api = Trips(client, TripJournal()) { Instant.parse("2026-12-28T08:00:00Z") }
            val saved = SavedTrip(
                owner = api,
                revision = Revision("trip-1", 1, "a".repeat(64)),
                edition = Edition.Rich,
                title = "Beijing",
                contentVersion = "structured.4",
            )
            val rows = api.reminders(saved, setOf(Kind.closed_day), code)
            assertEquals(1, rows.size)
            assertTrue("Expected &language=$expectedWire in ${seenPaths.single()}", seenPaths.single().contains("&language=$expectedWire"))
        }
    }
}
