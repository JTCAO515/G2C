package cn.go2china.android

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import cn.go2china.android.hk.push.G2CPushMessageRouter
import cn.go2china.android.hk.push.PushDispatchDecision
import cn.go2china.android.hk.push.PushRegistrationBridge
import cn.go2china.android.hk.push.UnconfiguredFcmBridge
import java.security.MessageDigest
import java.time.Instant

/**
 * Zero-key-safe FCM Push Receiver Skeleton (`hk` & `release` variants).
 *
 * Compiles cleanly and passes R8 without `google-services.json` or Firebase API keys in the repo.
 * Validates incoming push payloads through [G2CPushMessageRouter] (enforcing zero-PII, expiry,
 * account scope SHA-256 isolation, and strict `go2china.space` App Link validation) before
 * forwarding any action.
 */
object G2CPushHost {
    @Volatile
    var registrationBridge: PushRegistrationBridge = UnconfiguredFcmBridge

    fun activeScopeSha256(): String? {
        val scope = HkActiveSessionRegistry.current()?.scope?.takeIf { it.isNotBlank() } ?: return null
        return MessageDigest.getInstance("SHA-256")
            .digest(scope.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
    }

    fun handleIncomingData(data: Map<String, String>, now: Instant = Instant.now()): PushDispatchDecision =
        G2CPushMessageRouter.route(data = data, activeScopeDigest = activeScopeSha256(), now = now)
}

class G2CPushReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION_G2C_PUSH_DATA) return
        val extras = intent.extras ?: return
        val data = buildMap {
            for (key in extras.keySet()) {
                val value = extras.getString(key)
                if (value != null) put(key, value)
            }
        }
        // Validate fail-closed; silently drop expired, cross-account, or PII-bearing payloads.
        G2CPushHost.handleIncomingData(data)
    }

    companion object {
        const val ACTION_G2C_PUSH_DATA = "space.go2china.app.action.PUSH_DATA"
    }
}
