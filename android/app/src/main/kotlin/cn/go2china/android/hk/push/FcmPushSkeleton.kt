package cn.go2china.android.hk.push

import cn.go2china.android.hk.links.AppLinkDestination
import cn.go2china.android.hk.links.AppLinkRouter
import cn.go2china.android.hk.trips.PublicShowCardSanitizer
import java.time.Instant
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException

/**
 * Firebase Cloud Messaging (FCM) Push Receiver Skeleton (B110-6).
 *
 * Designed to compile, run R8, and pass full JVM unit tests with ZERO `google-services.json`
 * or Firebase API secrets in the repository. Once the Hong Kong corporate Firebase project is
 * provisioned externally, a thin `FirebaseMessagingService` delegates `onMessageReceived(data)`
 * and `onNewToken(token)` directly to [G2CPushMessageRouter] and [PushRegistrationBridge].
 */
enum class PushTopic(val wire: String, val requiresAccountScope: Boolean) {
    TRIP_REMINDER("trip_reminder", true),
    TICKET_RELEASE("ticket_release", false),
    PAYMENT_RECEIPT("payment_receipt", true),
    JOURNEY_UPDATE("journey_update", true),
    SILENT_SYNC("silent_sync", true);

    companion object {
        fun fromWire(raw: String?): PushTopic? = entries.firstOrNull { it.wire == raw }
    }
}

data class PushNotificationMessage(
    val messageId: String,
    val topic: PushTopic,
    val title: String?,
    val body: String?,
    val deepLink: AppLinkDestination?,
    val expiresAt: Instant?,
    val accountScopeDigest: String?,
)

sealed interface PushDispatchDecision {
    data class ShowNotification(val message: PushNotificationMessage) : PushDispatchDecision
    data class SilentRefresh(val topic: PushTopic, val messageId: String) : PushDispatchDecision
    data class Dropped(val reason: String) : PushDispatchDecision
}

/** Injectable token registration bridge; defaults to fail-closed no-op when FCM config is absent. */
interface PushRegistrationBridge {
    val isConfigured: Boolean
    fun registerDeviceToken(accountScope: String, fcmToken: String): Boolean
    fun unregisterDeviceToken(accountScope: String): Boolean
}

object UnconfiguredFcmBridge : PushRegistrationBridge {
    override val isConfigured: Boolean = false
    override fun registerDeviceToken(accountScope: String, fcmToken: String): Boolean = false
    override fun unregisterDeviceToken(accountScope: String): Boolean = false
}

object G2CPushMessageRouter {
    private val DIGEST_RE = Regex("^[0-9a-f]{64}$")
    private val MESSAGE_ID_RE = Regex("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

    /**
     * Validates an incoming FCM data payload fail-closed:
     * - Rejects unknown topics, invalid message IDs, expired messages, and cross-account scope mismatches.
     * - Enforces zero-PII on lock-screen push content (rejects passport, phone, room number, PNR, email, allergy quotes).
     * - Validates any embedded `deep_link` strictly through [AppLinkRouter].
     */
    fun route(
        data: Map<String, String>,
        activeScopeDigest: String?,
        now: Instant = Instant.now(),
    ): PushDispatchDecision {
        val messageId = data["message_id"]?.trim()
        if (messageId == null || !MESSAGE_ID_RE.matches(messageId)) {
            return PushDispatchDecision.Dropped("invalid_message_id")
        }
        val topic = PushTopic.fromWire(data["topic"]?.trim())
            ?: return PushDispatchDecision.Dropped("unknown_topic")

        val targetDigest = data["scope_sha256"]?.trim()?.takeIf { it.isNotEmpty() }
        val activeDigest = activeScopeDigest?.trim()?.takeIf { it.isNotEmpty() }
        if (topic.requiresAccountScope) {
            if (targetDigest == null) return PushDispatchDecision.Dropped("missing_scope_digest")
            if (!DIGEST_RE.matches(targetDigest)) return PushDispatchDecision.Dropped("invalid_scope_digest")
            if (activeDigest == null || targetDigest != activeDigest) {
                return PushDispatchDecision.Dropped("account_scope_mismatch")
            }
        } else if (targetDigest != null) {
            if (!DIGEST_RE.matches(targetDigest)) return PushDispatchDecision.Dropped("invalid_scope_digest")
            if (activeDigest == null || targetDigest != activeDigest) {
                return PushDispatchDecision.Dropped("account_scope_mismatch")
            }
        }

        val expiresAt = data["expires_at"]?.trim()?.takeIf { it.isNotEmpty() }?.let { raw ->
            try {
                OffsetDateTime.parse(raw).toInstant()
            } catch (_: DateTimeParseException) {
                return PushDispatchDecision.Dropped("invalid_expires_at")
            }
        }
        if (expiresAt != null && !expiresAt.isAfter(now)) {
            return PushDispatchDecision.Dropped("expired")
        }

        if (topic == PushTopic.SILENT_SYNC) {
            return PushDispatchDecision.SilentRefresh(topic, messageId)
        }

        val title = data["title"]?.trim()?.takeIf { it.isNotEmpty() && it.length <= 120 }
            ?: return PushDispatchDecision.Dropped("missing_title")
        val body = data["body"]?.trim()?.takeIf { it.isNotEmpty() && it.length <= 240 }
            ?: return PushDispatchDecision.Dropped("missing_body")

        // Zero-PII lock-screen redline: never display passport/phone/room/PNR/email/allergy quotes in OS notifications.
        if (PublicShowCardSanitizer.containsPrivateLeak(title) || PublicShowCardSanitizer.containsPrivateLeak(body)) {
            return PushDispatchDecision.Dropped("pii_detected_in_push")
        }

        val rawDeepLink = data["deep_link"]?.trim()?.takeIf { it.isNotEmpty() }
        val deepLink = if (rawDeepLink != null) {
            AppLinkRouter.parse(rawDeepLink) ?: return PushDispatchDecision.Dropped("unsafe_deep_link")
        } else {
            null
        }

        return PushDispatchDecision.ShowNotification(
            PushNotificationMessage(
                messageId = messageId,
                topic = topic,
                title = title,
                body = body,
                deepLink = deepLink,
                expiresAt = expiresAt,
                accountScopeDigest = targetDigest,
            ),
        )
    }
}
