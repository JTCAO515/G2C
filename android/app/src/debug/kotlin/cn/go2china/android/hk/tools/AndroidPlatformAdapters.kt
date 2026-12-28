package cn.go2china.android.hk.tools

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.telephony.euicc.EuiccManager
import android.util.AndroidRuntimeException
import androidx.browser.customtabs.CustomTabColorSchemeParams
import androidx.browser.customtabs.CustomTabsIntent
import cn.go2china.android.hk.commerce.EuiccCapabilityProbe
import cn.go2china.android.hk.commerce.EuiccSupportStatus
import cn.go2china.android.hk.commerce.L1LinkResolution

/**
 * Android hardware eUICC probe inspecting API level first (fail-closed on API 26–27),
 * `PackageManager.FEATURE_TELEPHONY_EUICC`, and `EuiccManager.isEnabled`.
 * Any OEM/permission runtime failure safely returns [EuiccSupportStatus.UNKNOWN] (fail-closed toward fallback guide).
 */
internal class SystemEuiccProbe(private val context: Context) : EuiccCapabilityProbe {
    override fun detect(): EuiccSupportStatus {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) {
            return EuiccSupportStatus.UNSUPPORTED_HARDWARE
        }
        return try {
            val pm = context.packageManager
            if (!pm.hasSystemFeature(PackageManager.FEATURE_TELEPHONY_EUICC)) {
                return EuiccSupportStatus.UNSUPPORTED_HARDWARE
            }
            val manager = context.getSystemService(Context.EUICC_SERVICE) as? EuiccManager
                ?: return EuiccSupportStatus.UNSUPPORTED_HARDWARE
            if (manager.isEnabled) {
                EuiccSupportStatus.SUPPORTED_AND_ENABLED
            } else {
                EuiccSupportStatus.HARDWARE_PRESENT_DISABLED
            }
        } catch (_: SecurityException) {
            EuiccSupportStatus.UNKNOWN
        } catch (_: RuntimeException) {
            EuiccSupportStatus.UNKNOWN
        }
    }
}

/**
 * Launches a validated [L1LinkResolution.OpenCustomTab] inside Chrome Custom Tabs with G2C plum styling,
 * gracefully falling back to the system browser when Chrome is absent (e.g. non-GMS Android devices in China)
 * and adding `FLAG_ACTIVITY_NEW_TASK` when invoked from a non-Activity Context.
 */
internal object CustomTabsLauncher {
    private const val BRAND_PLUM = 0xFF642966.toInt()

    fun launch(context: Context, resolution: L1LinkResolution.OpenCustomTab): Boolean {
        val uri = Uri.parse(resolution.url)
        if (!uri.scheme.equals("https", ignoreCase = true)) return false
        val needsNewTask = context !is Activity
        return try {
            val colors = CustomTabColorSchemeParams.Builder()
                .setToolbarColor(BRAND_PLUM)
                .setNavigationBarColor(Color.WHITE)
                .build()
            val customTabsIntent = CustomTabsIntent.Builder()
                .setDefaultColorSchemeParams(colors)
                .setShowTitle(true)
                .setShareState(CustomTabsIntent.SHARE_STATE_ON)
                .build()
            if (needsNewTask) {
                customTabsIntent.intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            customTabsIntent.launchUrl(context, uri)
            true
        } catch (_: ActivityNotFoundException) {
            launchSystemBrowserFallback(context, uri, needsNewTask)
        } catch (_: SecurityException) {
            false
        } catch (_: AndroidRuntimeException) {
            false
        }
    }

    private fun launchSystemBrowserFallback(context: Context, uri: Uri, needsNewTask: Boolean): Boolean = try {
        val fallback = Intent(Intent.ACTION_VIEW, uri).apply {
            if (needsNewTask) addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(fallback)
        true
    } catch (_: ActivityNotFoundException) {
        false
    } catch (_: SecurityException) {
        false
    } catch (_: AndroidRuntimeException) {
        false
    }
}
