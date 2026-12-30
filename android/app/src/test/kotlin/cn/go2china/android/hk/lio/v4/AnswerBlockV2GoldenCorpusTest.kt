package cn.go2china.android.hk.lio.v4

import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.security.MessageDigest
import java.time.Instant
import java.time.OffsetDateTime

class AnswerBlockV2GoldenCorpusTest {
    private fun readContractBytes(name: String): ByteArray =
        requireNotNull(javaClass.getResourceAsStream("/contracts/ui/$name")) {
            "Missing test resource /contracts/ui/$name"
        }.use { it.readBytes() }

    private fun sha256Hex(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    @Test
    fun lockedSchemaDigestMatchesCrossPlatformConstantByteForByte() {
        val schemaBytes = readContractBytes("AnswerBlock-v2.schema.json")
        assertEquals(AnswerBlockV2Identity.LOCKED_SCHEMA_SHA256, sha256Hex(schemaBytes))
    }

    @Test
    fun allPositiveAndNegativeExamplesMatchLockedContractCorpus() {
        val corpusText = readContractBytes("AnswerBlock-v2.examples.json").decodeToString()
        val corpus = JsonParser.parseString(corpusText).asJsonObject
        assertEquals("AnswerBlock.v2", corpus.get("schema").asString)
        val evalNow = OffsetDateTime.parse(corpus.get("evaluation_now").asString).toInstant()

        val positives = corpus.getAsJsonArray("positive")
        assertTrue("Expected non-empty positive corpus", positives.size() >= 10)
        for (item in positives) {
            val obj = item.asJsonObject
            val name = obj.get("name").asString
            val batchBytes = obj.get("batch").toString().toByteArray(Charsets.UTF_8)
            val decoded = AnswerBlockV2Validator.decodeAndValidate(batchBytes, now = evalNow)
            assertEquals("Positive case $name schema mismatch", "AnswerBlock.v2", decoded.schema)
            assertTrue("Positive case $name must contain blocks", decoded.blocks.isNotEmpty())
        }

        val negatives = corpus.getAsJsonArray("negative")
        assertTrue("Expected non-empty negative corpus", negatives.size() >= 10)
        for (item in negatives) {
            val obj = item.asJsonObject
            val name = obj.get("name").asString
            val expectedCode = obj.get("expected_code").asString
            val batchBytes = obj.get("batch").toString().toByteArray(Charsets.UTF_8)
            val ex = try {
                AnswerBlockV2Validator.decodeAndValidate(batchBytes, now = evalNow)
                fail("Negative case '$name' (expected $expectedCode) was unexpectedly accepted")
                return
            } catch (e: AnswerBlockV2ValidationException) {
                e
            }
            assertEquals("Negative case '$name' code mismatch", expectedCode, ex.code.wire)
        }
    }

    @Test
    fun unknownBlockKindAndDuplicateKeysFailClosed() {
        val unknownKindJson = """
            {
              "schema":"AnswerBlock.v2",
              "batch_id":"00000000-0000-0000-0000-000000000001",
              "view_ref":"00000000-0000-0000-0000-000000000002",
              "revision":1,"risk":"R3","release":"verified_batch",
              "blocks":[{"kind":"future_unknown_card","block_id":"00000000-0000-0000-0000-000000000099"}],
              "projection_id":"00000000-0000-0000-0000-000000000500",
              "authority_ref":"00000000-0000-0000-0000-000000000501"
            }
        """.trimIndent().toByteArray(Charsets.UTF_8)
        val unknownErr = assertThrows(AnswerBlockV2ValidationException::class.java) {
            AnswerBlockV2Validator.decodeAndValidate(unknownKindJson)
        }
        assertEquals(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, unknownErr.code)

        val dupKeyJson = """
            {
              "schema":"AnswerBlock.v2","schema":"AnswerBlock.v2",
              "batch_id":"00000000-0000-0000-0000-000000000001",
              "view_ref":"00000000-0000-0000-0000-000000000002",
              "revision":1,"risk":"R3","release":"verified_batch",
              "blocks":[{"kind":"prose","block_id":"00000000-0000-0000-0000-000000000010","runs":[{"type":"text","text":"ok"}]}],
              "projection_id":"00000000-0000-0000-0000-000000000500",
              "authority_ref":"00000000-0000-0000-0000-000000000501"
            }
        """.trimIndent().toByteArray(Charsets.UTF_8)
        val dupErr = assertThrows(AnswerBlockV2ValidationException::class.java) {
            AnswerBlockV2Validator.decodeAndValidate(dupKeyJson)
        }
        assertEquals(AnswerBlockV2ErrorCode.SCHEMA_VIOLATION, dupErr.code)
    }

    @Test
    fun expiredCommerceAndWidgetDegradeCleanlyAcrossAll8LocalesWithoutBypassingR11() {
        val now = Instant.parse("2026-12-27T15:00:00Z")
        val expiredBatch = """
            {
              "schema":"AnswerBlock.v2",
              "batch_id":"00000000-0000-0000-0000-000000000001",
              "view_ref":"00000000-0000-0000-0000-000000000002",
              "revision":1,"risk":"R3","release":"verified_batch",
              "blocks":[
                {
                  "kind":"inline_widget",
                  "block_id":"00000000-0000-0000-0000-000000000016",
                  "widget":"weather",
                  "snapshot_ref":"00000000-0000-0000-0000-000000000240",
                  "observed_at":"2026-12-27T10:00:00Z",
                  "expires_at":"2026-12-27T12:00:00Z"
                },
                {
                  "kind":"commerce_action_card",
                  "block_id":"00000000-0000-0000-0000-000000000018",
                  "category":"hotel",
                  "offer_ref":"00000000-0000-0000-0000-000000000260",
                  "target_ref":"00000000-0000-0000-0000-000000000261",
                  "partner":true,
                  "seller":"Sample Hotel Partner",
                  "mor":"Sample Merchant",
                  "cancellation_ref":"00000000-0000-0000-0000-000000000262",
                  "suitability":"verified",
                  "expires_at":"2026-12-27T13:00:00Z",
                  "action":"review_partner",
                  "policy_ref":"00000000-0000-0000-0000-000000000263"
                }
              ],
              "projection_id":"00000000-0000-0000-0000-000000000500",
              "authority_ref":"00000000-0000-0000-0000-000000000501"
            }
        """.trimIndent().toByteArray(Charsets.UTF_8)

        // Strict validation rejects expired widget/commerce.
        val strictErr = assertThrows(AnswerBlockV2ValidationException::class.java) {
            AnswerBlockV2Validator.decodeAndValidate(expiredBatch, now = now)
        }
        assertEquals(AnswerBlockV2ErrorCode.EXPIRED_WIDGET, strictErr.code)

        // Degradation converts expired blocks into localized prose across all 8 languages.
        for (locale in G2CLocale.entries) {
            val degraded = AnswerBlockV2Validator.decodeAndValidateDegradingExpired(expiredBatch, now = now, locale = locale)
            assertEquals(2, degraded.blocks.size)
            assertTrue(degraded.blocks.all { it is AnswerBlockV2Block.Prose })
            assertTrue(degraded.proseSummary.isNotBlank())
        }

        // Security invariant: an expired commerce_action_card targeting an official-exclusive venue MUST STILL FAIL (R11)!
        val palaceTarget = AnswerBlockV2Identity.officialVenueTargetRef("beijing.palace-museum")
        val expiredOfficialCommerce = expiredBatch.decodeToString()
            .replace("00000000-0000-0000-0000-000000000261", palaceTarget)
            .toByteArray(Charsets.UTF_8)
        val r11Err = assertThrows(AnswerBlockV2ValidationException::class.java) {
            AnswerBlockV2Validator.decodeAndValidateDegradingExpired(expiredOfficialCommerce, now = now)
        }
        assertEquals(AnswerBlockV2ErrorCode.OFFICIAL_EXCLUSIVE_COMMERCE_FORBIDDEN, r11Err.code)
    }

    @Test
    fun expiredVerifiedLinkAndTripDiffDegradeCleanlyPreservingOfficialSemantics() {
        val now = Instant.parse("2026-12-27T15:00:00Z")
        val palaceTarget = AnswerBlockV2Identity.officialVenueTargetRef("beijing.palace-museum")
        val batchJson = """
            {
              "schema":"AnswerBlock.v2",
              "batch_id":"00000000-0000-0000-0000-000000000001",
              "view_ref":"00000000-0000-0000-0000-000000000002",
              "revision":1,"risk":"R3","release":"verified_batch",
              "blocks":[
                {
                  "kind":"trip_diff_card",
                  "block_id":"00000000-0000-0000-0000-000000000014",
                  "proposal_ref":"00000000-0000-0000-0000-000000000220",
                  "expires_at":"2026-12-27T13:00:00Z",
                  "change_count":2,
                  "action":"review_diff",
                  "journey_ref":"00000000-0000-0000-0000-000000000221",
                  "read_set_ref":"00000000-0000-0000-0000-000000000222",
                  "diff_version":"journey-diff.2"
                },
                {
                  "kind":"verified_link_card",
                  "block_id":"00000000-0000-0000-0000-000000000017",
                  "evidence_ref":"00000000-0000-0000-0000-000000000250",
                  "target_ref":"$palaceTarget",
                  "scope":"official_only",
                  "label":"The Palace Museum Official Tickets",
                  "expires_at":"2026-12-27T13:30:00Z",
                  "action":"review_source",
                  "policy_ref":"00000000-0000-0000-0000-000000000252"
                },
                {
                  "kind":"verified_link_card",
                  "block_id":"00000000-0000-0000-0000-000000000019",
                  "evidence_ref":"00000000-0000-0000-0000-000000000253",
                  "target_ref":"00000000-0000-0000-0000-000000000254",
                  "scope":"source",
                  "label":"Beijing Metro Notice",
                  "expires_at":"2026-12-27T13:45:00Z",
                  "action":"review_source",
                  "policy_ref":"00000000-0000-0000-0000-000000000255"
                }
              ],
              "projection_id":"00000000-0000-0000-0000-000000000500",
              "authority_ref":"00000000-0000-0000-0000-000000000501"
            }
        """.trimIndent().toByteArray(Charsets.UTF_8)

        // Strict decode MUST still reject expired trip_diff_card / verified_link_card with EXPIRED_BLOCK.
        val strictErr = assertThrows(AnswerBlockV2ValidationException::class.java) {
            AnswerBlockV2Validator.decodeAndValidate(batchJson, now = now)
        }
        assertEquals(AnswerBlockV2ErrorCode.EXPIRED_BLOCK, strictErr.code)

        // Runtime degradation converts all 3 expired cards into localized prose and preserves official-only zero-commission badge.
        for (locale in G2CLocale.entries) {
            val degraded = AnswerBlockV2Validator.decodeAndValidateDegradingExpired(batchJson, now = now, locale = locale)
            assertEquals(3, degraded.blocks.size)
            assertTrue(degraded.blocks.all { it is AnswerBlockV2Block.Prose })
            val officialProse = (degraded.blocks[1] as AnswerBlockV2Block.Prose).plainText
            assertTrue(officialProse.contains("The Palace Museum Official Tickets"))
            assertTrue(officialProse.contains(cn.go2china.android.i18n.G2CCopy.officialChannelBadge(locale)))
        }
    }

    @Test
    fun all10OfficialExclusiveVenuesForbidCommerceAndRankingIgnoresCommission() {
        val alignment = JsonParser.parseString(
            readContractBytes("android-mvp-golden-alignment.v1.json").decodeToString(),
        ).asJsonObject
        val ab = alignment.getAsJsonObject("answer_block_v2")
        assertEquals(AnswerBlockV2Identity.LOCKED_SCHEMA_SHA256, ab.get("locked_schema_sha256").asString)

        val venues = ab.getAsJsonArray("official_exclusive_venues_10")
        assertEquals(10, venues.size())
        for (elem in venues) {
            val v = elem.asJsonObject
            val venueId = v.get("venue_id").asString
            val placeId = v.get("place_id").asString
            val computedTarget = AnswerBlockV2Identity.officialVenueTargetRef(venueId)
            val computedPlace = AnswerBlockV2Identity.placeRef(placeId)
            v.get("expected_target_ref")?.asString?.let { assertEquals(it, computedTarget) }
            v.get("expected_place_ref")?.asString?.let { assertEquals(it, computedPlace) }
            assertTrue(AnswerBlockV2Identity.isOfficialExclusiveTarget(computedTarget, "Any Seller", "Any MoR"))
            assertTrue(AnswerBlockV2Identity.isOfficialExclusiveTarget(computedPlace, "Any Seller", "Any MoR"))
        }

        // ADR-0018 R11: Commission permutation invariance test.
        val rawA = mapOf("place_id" to "pl_bj_gugong", "name" to "Palace Museum", "area_label" to "Beijing", "is_official" to true, "traveler_fit_bps" to 9500, "distance_meters" to 500, "commission_bps" to 0, "partner_boost" to 0)
        val rawB = mapOf("place_id" to "pl_bj_commercial", "name" to "Commercial Park", "area_label" to "Beijing", "is_official" to false, "traveler_fit_bps" to 8500, "distance_meters" to 400, "commission_bps" to 9900, "partner_boost" to 1000, "payout_usd" to 50)
        val rawAHighComm = rawA + mapOf("commission_bps" to 5000, "sponsored" to true)
        val rawBZeroComm = rawB + mapOf("commission_bps" to 0, "partner_boost" to 0, "payout_usd" to 0)

        val order1 = NeutralPlaceRanker.rank(listOf(rawA, rawB).map(NeutralPlaceRanker::projectNeutral)).map { it.placeId }
        val order2 = NeutralPlaceRanker.rank(listOf(rawAHighComm, rawBZeroComm).map(NeutralPlaceRanker::projectNeutral)).map { it.placeId }
        assertEquals(listOf("pl_bj_gugong", "pl_bj_commercial"), order1)
        assertEquals(order1, order2)
    }

    @Test
    fun r11DelegatesToUnified30VenueGuardIncluding8LangAndZeroWidthBypasses() {
        val neutralRef = "00000000-0000-0000-0000-000000000999"
        for (rule in cn.go2china.android.hk.commerce.CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES) {
            assertTrue(
                "Expected R11 block by venue targetRef for ${rule.venueId}",
                AnswerBlockV2Identity.isOfficialExclusiveTarget(
                    AnswerBlockV2Identity.officialVenueTargetRef(rule.venueId),
                    "Generic Partner",
                    "Partner MoR",
                ),
            )
            assertTrue(
                "Expected R11 block by English name for ${rule.venueId}",
                AnswerBlockV2Identity.isOfficialExclusiveTarget(neutralRef, rule.nameEn, "Partner MoR"),
            )
            assertTrue(
                "Expected R11 block by Chinese name for ${rule.venueId}",
                AnswerBlockV2Identity.isOfficialExclusiveTarget(neutralRef, "Generic Partner", rule.nameZh),
            )
        }
        // Zero-width format char & 8-language alias bypasses must all be blocked.
        for (bypass in listOf("故\u200B宫", "Palace\u200BMuseum", "Cité\u200B Interdite", "삼성퇴박물관", "ポタラ宮", "XMU", "X\u00ADMU")) {
            assertTrue(
                "Expected R11 block for bypass '$bypass'",
                AnswerBlockV2Identity.isOfficialExclusiveTarget(neutralRef, bypass, "Klook"),
            )
        }
        // Distinct non-official venues must NOT be falsely blocked.
        for (allowed in listOf(
            "Shanghai Museum (People's Square)",
            "Suzhou Museum, West Branch",
            "Nanjing Museum of Paleontology",
            "Guangdong Museum of Art",
            "京兆尹（雍和宫店）",
        )) {
            assertFalse(
                "Expected non-official '$allowed' to remain allowed",
                AnswerBlockV2Identity.isOfficialExclusiveTarget(neutralRef, allowed, "Klook"),
            )
        }
    }
}
