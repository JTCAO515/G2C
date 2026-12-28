package cn.go2china.android.hk.tools

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.telephony.euicc.EuiccManager
import androidx.browser.customtabs.CustomTabColorSchemeParams
import androidx.browser.customtabs.CustomTabsIntent
import cn.go2china.android.hk.commerce.EuiccCapabilityProbe
import cn.go2china.android.hk.commerce.EuiccSupportStatus
import cn.go2china.android.hk.commerce.L1LinkResolution

/**
 * Android hardware eUICC probe inspecting `PackageManager.FEATURE_TELEPHONY_EUICC`
 * and `EuiccManager.isEnabled` (API 28+; fail-closed to [EuiccSupportStatus.UNSUPPORTED_HARDWARE] on API 26–27).
 */
internal class SystemEuiccProbe(private val context: Context) : EuiccCapabilityProbe {
    override fun detect(): EuiccSupportStatus {
        val pm = context.packageManager
        val hasFeature = pm.hasSystemFeature(PackageManager.FEATURE_TELEPHONY_EUICC)
        if (!hasFeature || Build.VERSION.SDK_INT < Build.VERSION_CODES.P) {
            return EuiccSupportStatus.UNSUPPORTED_HARDWARE
        }
        val manager = context.getSystemService(Context.EUICC_SERVICE) as? EuiccManager
            ?: return EuiccSupportStatus.UNSUPPORTED_HARDWARE
        return if (manager.isEnabled) {
            EuiccSupportStatus.SUPPORTED_AND_ENABLED
        } else {
            EuiccSupportStatus.HARDWARE_PRESENT_DISABLED
        }
    }
}

/**
 * Launches a validated [L1LinkResolution.OpenCustomTab] inside Chrome Custom Tabs with G2C plum styling,
 * gracefully falling back to the system browser when Chrome is absent (e.g. non-GMS Android devices in China).
 */
internal object CustomTabsLauncher {
    private const val BRAND_PLUM = 0xFF642966.toInt()

    fun launch(context: Context, resolution: L1LinkResolution.OpenCustomTab): Boolean {
        val uri = Uri.parse(resolution.url)
        if (!uri.scheme.equals("https", ignoreCase = true)) return false
        return try {
            val colors = CustomTabColorSchemeParams.Builder()
                .setToolbarColor(BRAND_PLUM)
                .setNavigationBarColor(Color.WHITE)
                .build()
            val intent = CustomTabsIntent.Builder()
                .setDefaultColorSchemeParams(colors)
                .setShowTitle(true)
                .setShareState(CustomTabsIntent.SHARE_STATE_ON)
                .build()
            intent.launchUrl(context, uri)
            true
        } catch (_: ActivityNotFoundException) {
            try {
                val fallback = Intent(Intent.ACTION_VIEW, uri).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(fallback)
                true
            } catch (_: ActivityNotFoundException) {
                false
            }
        }
    }
}
