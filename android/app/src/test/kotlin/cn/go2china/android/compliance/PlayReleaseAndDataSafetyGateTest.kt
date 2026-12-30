package cn.go2china.android.compliance

import cn.go2china.android.hk.commerce.TripPassComplianceGate
import cn.go2china.android.hk.me.PlayDataSafetyValidator
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/**
 * Google Play MVP Phase 2 release-gate self-check suite:
 * - Machine-readable Data Safety declaration (`play-data-safety.v1.json`)
 * - Minimal release permissions + `AD_ID` removal + explicit `android:exported`
 * - Release `network_security_config.xml` forbidding cleartext HTTP & user CAs
 * - Gradle `compileSdk`/`targetSdk = 36`, fail-closed debug-key rejection & version gates
 * - ProGuard / R8 Full Mode log-stripping and DTO keep rules
 * - Zero fabricated Play Billing SKUs & zero external web checkout for digital Trip Pass
 */
class PlayReleaseAndDataSafetyGateTest {
    private fun appDir(): File {
        val candidates = listOf(File("."), File("app"), File("android/app"))
        return candidates.firstOrNull { File(it, "build.gradle.kts").isFile }
            ?: error("Could not locate android/app directory from ${File(".").absolutePath}")
    }

    @Test
    fun playDataSafetyManifestMatchesReleaseManifestAndComplianceRedlines() {
        val dir = appDir()
        val rawDeclaration = File(dir, "play-data-safety.v1.json").readText(Charsets.UTF_8)
        val declaration = PlayDataSafetyValidator.parseAndValidate(rawDeclaration)

        assertEquals(PlayDataSafetyValidator.EXPECTED_SCHEMA, declaration.schema)
        assertEquals("space.go2china.app", declaration.applicationId)
        assertTrue("Google Play requires targetSdk >= 36", declaration.targetSdk >= 36)
        assertEquals(26, declaration.minSdk)
        assertTrue(declaration.encryptedInTransit)
        assertFalse(declaration.cleartextTrafficPermitted)
        assertFalse(declaration.allowBackup)
        assertTrue(declaration.supportsAccountDeletion)
        assertEquals("https://go2china.space/account-deletion", declaration.accountDeletionUrl)
        assertEquals("https://go2china.space/privacy", declaration.privacyPolicyUrl)
        assertFalse(declaration.sellsUserData)
        assertFalse(declaration.usesAdvertisingId)
        assertTrue(declaration.adIdPermissionRemoved)
        assertTrue(declaration.zeroAdSdk)
        assertTrue("MVP must not fabricate Play Billing SKUs", declaration.playBillingDigitalSkus.isEmpty())
        assertEquals(TripPassComplianceGate.ACTIVE_ANDROID_SKUS, declaration.playBillingDigitalSkus)
        assertFalse(declaration.externalWebCheckoutForDigitalPass)
        assertEquals(
            TripPassComplianceGate.canShowExternalWebCheckoutForDigitalPass(),
            declaration.externalWebCheckoutForDigitalPass,
        )
        assertTrue("Expected at least 10 Data Safety entries", declaration.dataTypes.size >= 10)
        assertEquals(
            setOf(
                "android.permission.INTERNET",
                "android.permission.RECORD_AUDIO",
                "android.permission.ACCESS_COARSE_LOCATION",
                "android.permission.ACCESS_FINE_LOCATION",
                "android.permission.POST_NOTIFICATIONS",
            ),
            declaration.allowedReleasePermissions,
        )

        val releaseManifestXml = File(dir, "src/release/AndroidManifest.xml").readText(Charsets.UTF_8)
        val releaseAudit = PlayDataSafetyValidator.auditManifestXml(releaseManifestXml)
        PlayDataSafetyValidator.verifyReleaseManifestMatchesDeclaration(declaration, releaseAudit)

        // All non-release manifests must also stay free of forbidden permissions and cleartext overrides.
        val mainAudit = PlayDataSafetyValidator.auditManifestXml(
            File(dir, "src/main/AndroidManifest.xml").readText(Charsets.UTF_8),
        )
        assertEquals("false", mainAudit.allowBackup)
        assertEquals("false", mainAudit.usesCleartextTraffic)
        assertTrue((mainAudit.grantedPermissions intersect declaration.forbiddenPermissions).isEmpty())

        val hkAudit = PlayDataSafetyValidator.auditManifestXml(
            File(dir, "src/hk/AndroidManifest.xml").readText(Charsets.UTF_8),
        )
        assertTrue(PlayDataSafetyValidator.AD_ID_PERMISSION in hkAudit.removedPermissions)
        assertTrue((hkAudit.grantedPermissions intersect declaration.forbiddenPermissions).isEmpty())
        for (comp in hkAudit.components.filter { !it.removed }) {
            assertTrue(
                "Component ${comp.tag} ${comp.name} in hk manifest must set android:exported",
                comp.exported == "true" || comp.exported == "false",
            )
        }

        val probeManifest = File(dir, "src/hkProbe/AndroidManifest.xml")
        if (probeManifest.isFile) {
            val probeAudit = PlayDataSafetyValidator.auditManifestXml(probeManifest.readText(Charsets.UTF_8))
            assertTrue((probeAudit.grantedPermissions intersect declaration.forbiddenPermissions).isEmpty())
        }
    }

    @Test
    fun releaseNetworkSecurityConfigForbidsCleartextUserCaAndDebugOverrides() {
        val dir = appDir()
        val nscFile = File(dir, "src/release/res/xml/network_security_config.xml")
        assertTrue("Missing release network_security_config.xml", nscFile.isFile)
        val rawNsc = nscFile.readText(Charsets.UTF_8)
        PlayDataSafetyValidator.auditReleaseNetworkSecurityConfig(rawNsc)

        val badConfigs = listOf(
            """<network-security-config><base-config cleartextTrafficPermitted="true"><trust-anchors><certificates src="system"/></trust-anchors></base-config></network-security-config>""",
            """<network-security-config><base-config cleartextTrafficPermitted="false"><trust-anchors><certificates src="system"/><certificates src="user"/></trust-anchors></base-config></network-security-config>""",
            """<network-security-config><base-config cleartextTrafficPermitted="false"><trust-anchors><certificates src="system"/></trust-anchors></base-config><domain-config cleartextTrafficPermitted="true"><domain includeSubdomains="true">api.go2china.space</domain></domain-config></network-security-config>""",
            """<network-security-config><base-config cleartextTrafficPermitted="false"><trust-anchors><certificates src="system"/></trust-anchors></base-config><debug-overrides><trust-anchors><certificates src="user"/></trust-anchors></debug-overrides></network-security-config>""",
        )
        for (bad in badConfigs) {
            assertThrows(IllegalArgumentException::class.java) {
                PlayDataSafetyValidator.auditReleaseNetworkSecurityConfig(bad)
            }
        }
    }

    @Test
    fun dataSafetyValidatorRejectsTamperedDeclarationsAndManifestRegressions() {
        val dir = appDir()
        val validJson = File(dir, "play-data-safety.v1.json").readText(Charsets.UTF_8)
        val declaration = PlayDataSafetyValidator.parseAndValidate(validJson)

        val badDeclarations = listOf(
            validJson.replace(""""target_sdk": 36""", """"target_sdk": 34"""),
            validJson.replace(""""cleartext_traffic_permitted": false""", """"cleartext_traffic_permitted": true"""),
            validJson.replace(""""play_billing_digital_skus": []""", """"play_billing_digital_skus": ["trip_pass_14d"]"""),
            validJson.replace(
                """"external_web_checkout_for_digital_pass": false""",
                """"external_web_checkout_for_digital_pass": true""",
            ),
            validJson.replace(""""sells_user_data": false""", """"sells_user_data": true"""),
            validJson.replace(""""schema":""", """"schema": "dup", "schema":"""),
        )
        for (bad in badDeclarations) {
            assertThrows(IllegalArgumentException::class.java) {
                PlayDataSafetyValidator.parseAndValidate(bad)
            }
        }

        val validManifest = File(dir, "src/release/AndroidManifest.xml").readText(Charsets.UTF_8)
        val badManifests = listOf(
            validManifest.replace("""tools:node="remove"""", ""),
            validManifest.replace(
                """android:usesCleartextTraffic="false"""",
                """android:usesCleartextTraffic="true"""",
            ),
            validManifest.replace(
                """android:networkSecurityConfig="@xml/network_security_config"""",
                "",
            ),
            validManifest.replace(
                """android:name=".G2CPushReceiver"
            android:exported="false"""",
                """android:name=".G2CPushReceiver"
            android:exported="true"""",
            ),
            validManifest.replace(
                """<application""",
                """<uses-permission android:name="android.permission.ACCESS_BACKGROUND_LOCATION"/><application""",
            ),
        )
        for (badXml in badManifests) {
            assertThrows(IllegalArgumentException::class.java) {
                val audit = PlayDataSafetyValidator.auditManifestXml(badXml)
                PlayDataSafetyValidator.verifyReleaseManifestMatchesDeclaration(declaration, audit)
            }
        }
    }

    @Test
    fun gradleBuildAndProguardEnforceSdk36SigningVersionAndLogStripGates() {
        val dir = appDir()
        val gradle = File(dir, "build.gradle.kts").readText(Charsets.UTF_8)
        val proguard = File(dir, "proguard-rules.pro").readText(Charsets.UTF_8)

        assertTrue("Expected compileSdk = 36", gradle.contains("compileSdk = 36"))
        assertTrue("Expected targetSdk = 36", gradle.contains("targetSdk = 36"))
        assertTrue(gradle.contains("androiddebugkey"))
        assertTrue(gradle.contains("debug.keystore"))
        assertTrue(gradle.contains("signingConfig = if (hasExternalReleaseSigning) signingConfigs.getByName(\"externalRelease\") else null"))
        assertTrue(gradle.contains("resolvedVersionCode"))
        assertTrue(gradle.contains("resolvedVersionName"))
        assertTrue(gradle.contains("api.go2china.space"))
        assertTrue(gradle.contains("g2cReleaseApiHost"))
        assertTrue(gradle.contains("releaseApiHost != \"api.go2china.space\""))

        for (rule in listOf(
            "public static int v(...);",
            "public static int d(...);",
            "public static int i(...);",
            "-keep class cn.go2china.android.hk.me.PlayDataSafety*",
            "-keep class cn.go2china.android.hk.lio.v4.LioV4Cursor*",
            "-keep class cn.go2china.android.hk.lio.v4.LioV4Snapshot*",
            "-keep class cn.go2china.android.hk.lio.v4.LioV4Turn*",
        )) {
            assertTrue("Missing ProGuard rule: $rule", proguard.contains(rule))
        }
    }

    @Test
    fun noAnthropicOrClaudeVendorCopyRemainsInAndroidProductionSources() {
        val dir = appDir()
        val prodSourceDirs = listOf("src/main", "src/debug", "src/hk", "src/hkShared", "src/release")
            .map { File(dir, it) }
            .filter { it.isDirectory }
        assertTrue("Expected production Android source directories", prodSourceDirs.isNotEmpty())
        val forbiddenVendorTokens = listOf("anthropic", "privacy@anthropic.com", "ai model claude")
        val standaloneClaudeRe = Regex("\\bclaude\\b")
        for (root in prodSourceDirs) {
            root.walkTopDown()
                .filter { it.isFile && (it.extension == "kt" || it.extension == "xml") }
                .forEach { file ->
                    val lowered = file.readText(Charsets.UTF_8).lowercase()
                    for (token in forbiddenVendorTokens) {
                        assertFalse(
                            "Forbidden legacy vendor token '$token' found in ${file.path}",
                            token in lowered,
                        )
                    }
                    assertFalse(
                        "Forbidden legacy vendor word 'claude' found in ${file.path}",
                        standaloneClaudeRe.containsMatchIn(lowered),
                    )
                }
        }
    }

    @Test
    fun customTabsL1RouterAndAnswerBlockV2CoverAll30OfficialExclusiveVenues() {
        val routerIds = cn.go2china.android.hk.commerce.CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES.map { it.venueId }
        val v2Ids = cn.go2china.android.hk.lio.v4.AnswerBlockV2Identity.OFFICIAL_EXCLUSIVE_VENUE_IDS
        assertEquals(30, routerIds.size)
        assertEquals(30, routerIds.distinct().size)
        assertEquals(routerIds.toSet(), v2Ids.toSet())
    }
}
