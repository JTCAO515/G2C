package cn.go2china.android.hk.me

import cn.go2china.android.hk.commerce.TripPassComplianceGate
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.google.gson.Strictness
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.io.ByteArrayInputStream
import java.io.IOException
import javax.xml.XMLConstants
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Machine-readable Google Play Data Safety declaration model & fail-closed release audit validator
 * (Blueprint §2.3 / §2.4).
 *
 * Ensures the declared Play Console Data Safety form stays strictly synchronized with:
 * - AndroidManifest.xml minimal permissions, `AD_ID` removal, and explicit `android:exported` checks
 * - Release `network_security_config.xml` (cleartext forbidden, system CA trust anchors only)
 * - ADR-0006 / Google Play Billing boundaries (zero fabricated SKUs, zero external web checkout for digital pass)
 */
data class PlayDataSafetyEntry(
    val category: String,
    val dataType: String,
    val collected: Boolean,
    val shared: Boolean,
    val ephemeral: Boolean,
    val required: Boolean,
    val purposes: List<String>,
    val permissions: List<String>,
    val storageNote: String,
)

data class PlayDataSafetyDeclaration(
    val schema: String,
    val applicationId: String,
    val targetSdk: Int,
    val minSdk: Int,
    val encryptedInTransit: Boolean,
    val cleartextTrafficPermitted: Boolean,
    val allowBackup: Boolean,
    val supportsAccountDeletion: Boolean,
    val inAppDeletionPath: String,
    val accountDeletionUrl: String,
    val privacyPolicyUrl: String,
    val sellsUserData: Boolean,
    val usesAdvertisingId: Boolean,
    val adIdPermissionRemoved: Boolean,
    val zeroAdSdk: Boolean,
    val playBillingDigitalSkus: List<String>,
    val externalWebCheckoutForDigitalPass: Boolean,
    val allowedReleasePermissions: Set<String>,
    val forbiddenPermissions: Set<String>,
    val dataTypes: List<PlayDataSafetyEntry>,
)

data class ManifestComponentAudit(
    val tag: String,
    val name: String,
    val exported: String?,
    val removed: Boolean,
)

data class ManifestAuditSummary(
    val grantedPermissions: Set<String>,
    val removedPermissions: Set<String>,
    val components: List<ManifestComponentAudit>,
    val allowBackup: String?,
    val usesCleartextTraffic: String?,
    val networkSecurityConfig: String?,
    val debuggable: String?,
)

object PlayDataSafetyValidator {
    const val EXPECTED_SCHEMA = "G2C-Android-Play-Data-Safety.v1"
    const val EXPECTED_APPLICATION_ID = "space.go2china.app"
    const val MINIMUM_GOOGLE_PLAY_TARGET_SDK = 36
    const val AD_ID_PERMISSION = "com.google.android.gms.permission.AD_ID"

    private val ALLOWED_PURPOSES = setOf(
        "App functionality",
        "Analytics",
        "Developer communications",
        "Fraud prevention, security, and compliance",
        "Personalization",
        "Account management",
    )

    fun parseAndValidate(rawJson: String): PlayDataSafetyDeclaration {
        val root = parseStrictJsonObject(rawJson)
        val schema = root.requireNonBlankString("schema")
        require(schema == EXPECTED_SCHEMA) { "Unexpected Play Data Safety schema: $schema" }
        val applicationId = root.requireNonBlankString("application_id")
        require(applicationId == EXPECTED_APPLICATION_ID) { "Unexpected application_id: $applicationId" }
        val targetSdk = root.requireInt("target_sdk")
        val minSdk = root.requireInt("min_sdk")
        require(targetSdk >= MINIMUM_GOOGLE_PLAY_TARGET_SDK) {
            "Google Play requires target_sdk >= $MINIMUM_GOOGLE_PLAY_TARGET_SDK, got $targetSdk"
        }
        require(minSdk in 26..targetSdk) { "Invalid min_sdk: $minSdk" }

        val encryptedInTransit = root.requireBool("encrypted_in_transit")
        val cleartextPermitted = root.requireBool("cleartext_traffic_permitted")
        val allowBackup = root.requireBool("allow_backup")
        val supportsDeletion = root.requireBool("supports_account_deletion")
        val inAppDeletionPath = root.requireNonBlankString("in_app_deletion_path")
        val deletionUrl = root.requireNonBlankString("account_deletion_url")
        val privacyUrl = root.requireNonBlankString("privacy_policy_url")
        val sellsUserData = root.requireBool("sells_user_data")
        val usesAdvertisingId = root.requireBool("uses_advertising_id")
        val adIdRemoved = root.requireBool("ad_id_permission_removed")
        val zeroAdSdk = root.requireBool("zero_ad_sdk")
        val skus = root.requireStringList("play_billing_digital_skus")
        val externalWebPass = root.requireBool("external_web_checkout_for_digital_pass")
        val allowedPermissions = root.requireStringList("allowed_release_permissions").toSet()
        val forbiddenPermissions = root.requireStringList("forbidden_permissions").toSet()

        require(encryptedInTransit) { "All collected data must be encrypted in transit" }
        require(!cleartextPermitted) { "Cleartext HTTP traffic must be disabled in release" }
        require(!allowBackup) { "allowBackup must be false to protect encrypted credentials" }
        require(supportsDeletion) { "Google Play Account Deletion Policy requires deletion support" }
        require(deletionUrl == "https://go2china.space/account-deletion") { "Invalid account_deletion_url: $deletionUrl" }
        require(privacyUrl == "https://go2china.space/privacy") { "Invalid privacy_policy_url: $privacyUrl" }
        require(!sellsUserData) { "sells_user_data must remain false" }
        require(!usesAdvertisingId && adIdRemoved && zeroAdSdk) { "Advertising ID / ad SDK must remain disabled" }
        require(AD_ID_PERMISSION in forbiddenPermissions) { "AD_ID must be listed in forbidden_permissions" }
        require((allowedPermissions intersect forbiddenPermissions).isEmpty()) {
            "allowed_release_permissions and forbidden_permissions must be disjoint"
        }
        require(skus == TripPassComplianceGate.ACTIVE_ANDROID_SKUS) {
            "play_billing_digital_skus must match TripPassComplianceGate.ACTIVE_ANDROID_SKUS"
        }
        require(externalWebPass == TripPassComplianceGate.canShowExternalWebCheckoutForDigitalPass()) {
            "external_web_checkout_for_digital_pass must match TripPassComplianceGate"
        }

        val rawEntries = root.get("data_types")?.takeIf { it.isJsonArray }?.asJsonArray
            ?: throw IllegalArgumentException("Missing data_types array")
        require(rawEntries.size() >= 8) { "Expected complete Data Safety data_types catalog" }

        val entries = mutableListOf<PlayDataSafetyEntry>()
        val seenPairs = mutableSetOf<Pair<String, String>>()
        for (item in rawEntries) {
            require(item.isJsonObject) { "data_types entry must be an object" }
            val obj = item.asJsonObject
            val category = obj.requireNonBlankString("category")
            val dataType = obj.requireNonBlankString("data_type")
            require(seenPairs.add(category to dataType)) { "Duplicate Data Safety entry: $category / $dataType" }
            val collected = obj.requireBool("collected")
            val shared = obj.requireBool("shared")
            val ephemeral = obj.requireBool("ephemeral")
            val required = obj.requireBool("required")
            val purposes = obj.requireStringList("purposes")
            val permissions = obj.requireStringList("permissions")
            val storageNote = obj.requireNonBlankString("storage_note")

            require(collected) { "Declared data_types entry must describe collected data: $dataType" }
            require(!shared) { "Third-party ad/data-broker sharing must remain false for $dataType" }
            require(purposes.isNotEmpty() && purposes.all { it in ALLOWED_PURPOSES }) {
                "Invalid Data Safety purposes for $dataType: $purposes"
            }
            require(permissions.isNotEmpty() && permissions.all { it in allowedPermissions }) {
                "Permission for $dataType is not in allowed_release_permissions: $permissions"
            }
            entries += PlayDataSafetyEntry(
                category = category,
                dataType = dataType,
                collected = collected,
                shared = shared,
                ephemeral = ephemeral,
                required = required,
                purposes = purposes,
                permissions = permissions,
                storageNote = storageNote,
            )
        }

        // Every allowed release permission must be accounted for by at least one declared Data Safety entry.
        val coveredPermissions = entries.flatMap { it.permissions }.toSet()
        require(coveredPermissions == allowedPermissions) {
            "Data Safety permission coverage mismatch: missing=${allowedPermissions - coveredPermissions}"
        }

        return PlayDataSafetyDeclaration(
            schema = schema,
            applicationId = applicationId,
            targetSdk = targetSdk,
            minSdk = minSdk,
            encryptedInTransit = encryptedInTransit,
            cleartextTrafficPermitted = cleartextPermitted,
            allowBackup = allowBackup,
            supportsAccountDeletion = supportsDeletion,
            inAppDeletionPath = inAppDeletionPath,
            accountDeletionUrl = deletionUrl,
            privacyPolicyUrl = privacyUrl,
            sellsUserData = sellsUserData,
            usesAdvertisingId = usesAdvertisingId,
            adIdPermissionRemoved = adIdRemoved,
            zeroAdSdk = zeroAdSdk,
            playBillingDigitalSkus = skus,
            externalWebCheckoutForDigitalPass = externalWebPass,
            allowedReleasePermissions = allowedPermissions,
            forbiddenPermissions = forbiddenPermissions,
            dataTypes = entries,
        )
    }

    fun auditManifestXml(rawXml: String): ManifestAuditSummary {
        val doc = parseSafeXml(rawXml)
        val granted = linkedSetOf<String>()
        val removed = linkedSetOf<String>()
        val perms = doc.getElementsByTagName("uses-permission")
        for (i in 0 until perms.length) {
            val el = perms.item(i)
            val attrs = el.attributes ?: continue
            val name = attrs.getNamedItem("android:name")?.nodeValue ?: continue
            val toolsNode = attrs.getNamedItem("tools:node")?.nodeValue
            if (toolsNode == "remove") {
                removed += name
            } else {
                granted += name
            }
        }

        val components = mutableListOf<ManifestComponentAudit>()
        for (tag in listOf("activity", "activity-alias", "service", "receiver", "provider")) {
            val nodes = doc.getElementsByTagName(tag)
            for (i in 0 until nodes.length) {
                val attrs = nodes.item(i).attributes ?: continue
                val name = attrs.getNamedItem("android:name")?.nodeValue ?: continue
                val toolsNode = attrs.getNamedItem("tools:node")?.nodeValue
                val exported = attrs.getNamedItem("android:exported")?.nodeValue
                components += ManifestComponentAudit(
                    tag = tag,
                    name = name,
                    exported = exported,
                    removed = toolsNode == "remove",
                )
            }
        }

        val appNodes = doc.getElementsByTagName("application")
        val appAttrs = if (appNodes.length > 0) appNodes.item(0).attributes else null
        return ManifestAuditSummary(
            grantedPermissions = granted,
            removedPermissions = removed,
            components = components,
            allowBackup = appAttrs?.getNamedItem("android:allowBackup")?.nodeValue,
            usesCleartextTraffic = appAttrs?.getNamedItem("android:usesCleartextTraffic")?.nodeValue,
            networkSecurityConfig = appAttrs?.getNamedItem("android:networkSecurityConfig")?.nodeValue,
            debuggable = appAttrs?.getNamedItem("android:debuggable")?.nodeValue,
        )
    }

    fun auditReleaseNetworkSecurityConfig(rawXml: String) {
        val doc = parseSafeXml(rawXml)
        val baseConfigs = doc.getElementsByTagName("base-config")
        require(baseConfigs.length == 1) { "network_security_config must define exactly one <base-config>" }
        val baseCleartext = baseConfigs.item(0).attributes?.getNamedItem("cleartextTrafficPermitted")?.nodeValue
        require(baseCleartext == "false") { "base-config must set cleartextTrafficPermitted=\"false\"" }

        val domainConfigs = doc.getElementsByTagName("domain-config")
        for (i in 0 until domainConfigs.length) {
            val cleartext = domainConfigs.item(i).attributes?.getNamedItem("cleartextTrafficPermitted")?.nodeValue
            require(cleartext != "true") { "Release network_security_config must never allow cleartext domain-config" }
        }

        val debugOverrides = doc.getElementsByTagName("debug-overrides")
        require(debugOverrides.length == 0) { "Release network_security_config must not declare <debug-overrides>" }

        val certs = doc.getElementsByTagName("certificates")
        require(certs.length >= 1) { "Release network_security_config must declare system trust anchors" }
        var hasSystem = false
        for (i in 0 until certs.length) {
            val src = certs.item(i).attributes?.getNamedItem("src")?.nodeValue
            require(src == "system") { "Release trust-anchors must allow only system certificates, found: $src" }
            hasSystem = true
        }
        require(hasSystem) { "Missing system certificate trust anchor" }
    }

    fun verifyReleaseManifestMatchesDeclaration(
        declaration: PlayDataSafetyDeclaration,
        releaseManifest: ManifestAuditSummary,
    ) {
        require(releaseManifest.grantedPermissions == declaration.allowedReleasePermissions) {
            "Release manifest permissions drift: expected=${declaration.allowedReleasePermissions}, actual=${releaseManifest.grantedPermissions}"
        }
        val leakedForbidden = releaseManifest.grantedPermissions intersect declaration.forbiddenPermissions
        require(leakedForbidden.isEmpty()) { "Forbidden permissions present in release manifest: $leakedForbidden" }
        require(AD_ID_PERMISSION in releaseManifest.removedPermissions) {
            "Release manifest must remove $AD_ID_PERMISSION via tools:node=\"remove\""
        }
        require(releaseManifest.allowBackup == "false") { "Release manifest must set android:allowBackup=\"false\"" }
        require(releaseManifest.usesCleartextTraffic == "false") {
            "Release manifest must set android:usesCleartextTraffic=\"false\""
        }
        require(releaseManifest.networkSecurityConfig == "@xml/network_security_config") {
            "Release manifest must wire android:networkSecurityConfig=\"@xml/network_security_config\""
        }
        require(releaseManifest.debuggable != "true") { "Release manifest must never set android:debuggable=\"true\"" }

        val activeComponents = releaseManifest.components.filter { !it.removed }
        require(activeComponents.isNotEmpty()) { "Release manifest must declare active components" }
        for (comp in activeComponents) {
            require(comp.exported == "true" || comp.exported == "false") {
                "Component ${comp.tag} ${comp.name} must explicitly declare android:exported"
            }
            if (comp.tag == "provider" || comp.tag == "receiver" || comp.tag == "service") {
                require(comp.exported == "false") {
                    "Non-activity component ${comp.tag} ${comp.name} must be android:exported=\"false\""
                }
            }
        }
        val exportedActivities = activeComponents.filter { it.tag == "activity" && it.exported == "true" }
        require(exportedActivities.map { it.name } == listOf(".HongKongActivity")) {
            "Only .HongKongActivity may be exported=\"true\" in release, got ${exportedActivities.map { it.name }}"
        }
    }

    private fun parseSafeXml(rawXml: String): org.w3c.dom.Document {
        val factory = DocumentBuilderFactory.newInstance().apply {
            setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true)
            setFeature("http://apache.org/xml/features/disallow-doctype-decl", true)
            isExpandEntityReferences = false
        }
        return factory.newDocumentBuilder().parse(ByteArrayInputStream(rawXml.toByteArray(Charsets.UTF_8)))
    }

    private fun parseStrictJsonObject(rawJson: String): JsonObject = try {
        JsonReader(rawJson.reader()).use { reader ->
            reader.strictness = Strictness.STRICT
            val parsed = readStrictElement(reader, depth = 0)
            require(reader.peek() == JsonToken.END_DOCUMENT && parsed.isJsonObject) {
                "Play Data Safety manifest must be a single JSON object"
            }
            parsed.asJsonObject
        }
    } catch (e: IOException) {
        throw IllegalArgumentException("Malformed Play Data Safety JSON: ${e.message}", e)
    } catch (e: JsonParseException) {
        throw IllegalArgumentException("Invalid Play Data Safety JSON: ${e.message}", e)
    }

    private fun readStrictElement(reader: JsonReader, depth: Int): com.google.gson.JsonElement {
        require(depth <= 16) { "JSON nesting too deep" }
        return when (reader.peek()) {
            JsonToken.BEGIN_OBJECT -> {
                reader.beginObject()
                val obj = JsonObject()
                val seen = mutableSetOf<String>()
                while (reader.hasNext()) {
                    val key = reader.nextName()
                    require(seen.add(key)) { "Duplicate JSON key '$key'" }
                    obj.add(key, readStrictElement(reader, depth + 1))
                }
                reader.endObject()
                obj
            }
            JsonToken.BEGIN_ARRAY -> {
                reader.beginArray()
                val arr = com.google.gson.JsonArray()
                while (reader.hasNext()) {
                    arr.add(readStrictElement(reader, depth + 1))
                }
                reader.endArray()
                arr
            }
            JsonToken.STRING, JsonToken.NUMBER, JsonToken.BOOLEAN, JsonToken.NULL -> JsonParser.parseReader(reader)
            else -> throw IllegalArgumentException("Unexpected JSON token")
        }
    }

    private fun JsonObject.requireNonBlankString(key: String): String {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonPrimitive && el.asJsonPrimitive.isString && el.asString.isNotBlank()) { "Invalid $key" }
        return el.asString
    }

    private fun JsonObject.requireBool(key: String): Boolean {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonPrimitive && el.asJsonPrimitive.isBoolean) { "Expected boolean for $key" }
        return el.asBoolean
    }

    private fun JsonObject.requireInt(key: String): Int {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonPrimitive && el.asJsonPrimitive.isNumber) { "Expected integer for $key" }
        return el.asString.toIntOrNull() ?: throw IllegalArgumentException("Invalid integer for $key")
    }

    private fun JsonObject.requireStringList(key: String): List<String> {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonArray) { "Expected array for $key" }
        return el.asJsonArray.map { item ->
            require(item.isJsonPrimitive && item.asJsonPrimitive.isString && item.asString.isNotBlank()) {
                "Invalid string element in $key"
            }
            item.asString
        }
    }
}
