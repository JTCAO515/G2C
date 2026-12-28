package cn.go2china.android.hk.auth

import java.security.MessageDigest

internal fun authSha256(value: String): String = MessageDigest.getInstance("SHA-256")
    .digest(value.toByteArray(Charsets.UTF_8))
    .joinToString("") { "%02x".format(it) }

internal enum class SignInProvider(val wireName: String) {
    APPLE("apple"),
    GOOGLE("google"),
    EMAIL("email"),
    PASSWORD("password"),
    INVITE("invite");

    fun label(language: String): String = when (this) {
        APPLE -> language.copyText("Sign in with Apple", "通过 Apple 登录")
        GOOGLE -> language.copyText("Sign in with Google", "使用 Google 账号登录")
        EMAIL -> language.copyText("Email code", "邮箱验证码")
        PASSWORD -> language.copyText("Email and password", "邮箱和密码")
        INVITE -> language.copyText("Invite code", "内部测试邀请码")
    }

    val isThirdParty: Boolean get() = this == APPLE || this == GOOGLE
}

private fun String.copyText(en: String, zh: String) = if (this == "zh") zh else en

internal enum class ProviderUnavailableReason {
    DISCOVERY_UNAVAILABLE,
    SERVER_DISABLED,
    NOT_CONFIGURED_ON_ANDROID,
    PLATFORM_UNSUPPORTED,
    PAIRING_REQUIRED,
}

internal data class ProviderAvailability(
    val provider: SignInProvider,
    val serverListed: Boolean,
    val clientConfigured: Boolean,
    val available: Boolean,
    val reason: ProviderUnavailableReason?,
) {
    fun reasonCopy(language: String): String? = when (reason) {
        null -> null
        ProviderUnavailableReason.DISCOVERY_UNAVAILABLE -> language.copyText(
            "Couldn’t verify which sign-in methods are open right now. You can retry, use an invite code, or open local help.",
            "暂时无法确认当前开放的登录方式。你可以重试、使用邀请码或查看本地协助。",
        )
        ProviderUnavailableReason.SERVER_DISABLED -> when (provider) {
            SignInProvider.APPLE -> language.copyText(
                "Sign in with Apple isn’t open on the server right now. Choose another method or use an invite code.",
                "服务端暂未开放 Apple 登录。请改用其他方式或内部测试邀请码。",
            )
            SignInProvider.GOOGLE -> language.copyText(
                "Sign in with Google isn’t open on the server right now. Choose another method or use an invite code.",
                "服务端暂未开放 Google 登录。请改用其他方式或内部测试邀请码。",
            )
            SignInProvider.EMAIL -> language.copyText(
                "Email code sign-in isn’t open on the server right now. Try another method or an invite code.",
                "服务端暂未开放邮箱验证码登录。请改用其他方式或邀请码。",
            )
            SignInProvider.PASSWORD -> language.copyText(
                "Password sign-in isn’t open on the server right now. Try another method or an invite code.",
                "服务端暂未开放密码登录。请改用其他方式或邀请码。",
            )
            SignInProvider.INVITE -> null
        }
        ProviderUnavailableReason.NOT_CONFIGURED_ON_ANDROID -> when (provider) {
            SignInProvider.GOOGLE -> language.copyText(
                "This Android build doesn’t have Google sign-in credentials configured yet. Use email or an invite code instead.",
                "此 Android 构建尚未配置 Google 登录凭据。请改用邮箱登录或内部测试邀请码。",
            )
            SignInProvider.APPLE -> language.copyText(
                "This Android build doesn’t have Apple sign-in configured yet. Use email or an invite code instead.",
                "此 Android 构建尚未配置 Apple 登录回调。请改用邮箱登录或内部测试邀请码。",
            )
            else -> language.copyText(
                "This sign-in method isn’t configured in this Android build. Choose another option.",
                "此 Android 构建未配置该登录方式，请选择其他方式。",
            )
        }
        ProviderUnavailableReason.PLATFORM_UNSUPPORTED -> language.copyText(
            "Sign in with Apple isn’t available natively on this Android device. Use email or an invite code instead.",
            "此 Android 设备暂不支持原生 Apple 登录。请改用邮箱登录或内部测试邀请码。",
        )
        ProviderUnavailableReason.PAIRING_REQUIRED -> language.copyText(
            "Google sign-in stays paused until Sign in with Apple is also ready for this build. Use email or an invite code.",
            "按当前准入规则，在 Apple 登录同时就绪前 Google 登录暂不开放。请改用邮箱登录或邀请码。",
        )
    }
}

/**
 * Client-side readiness gate for ADR-0011. No OAuth client IDs or redirect secrets live in code;
 * third-party providers default to unconfigured until a real build registers a verified adapter.
 */
internal data class ProviderReadinessConfig(
    val configuredProviders: Set<SignInProvider> = emptySet(),
    val enforceAppleWithGoogle: Boolean = false,
)

/**
 * Adapter boundary supplied by an outer Android integration layer (e.g. Wave 2).
 * Never hardcode secrets or return synthetic tokens from an adapter.
 */
internal interface SignInProviderAdapter {
    val provider: SignInProvider
    val isConfigured: Boolean

    /** Obtains an ID token bound to the SHA-256 hash of the server nonce, or null if cancelled. */
    fun obtainIdToken(nonceSha256: String): String?
}

/**
 * Runtime registry for externally provisioned Android third-party sign-in adapters.
 * Defaults to empty (fail-closed): production Google Play MVP ships live Email Password + 6-digit
 * Email OTP sign-in and hides unconfigured third-party buttons so zero dead/placeholder buttons appear.
 */
internal object HkSignInProviderRegistry {
    @Volatile
    var adapters: Map<SignInProvider, SignInProviderAdapter> = emptyMap()
}

internal data class SignInOptionsModel(
    val providers: List<ProviderAvailability>,
    val discoveryFailed: Boolean,
) {
    fun availability(provider: SignInProvider): ProviderAvailability =
        providers.first { it.provider == provider }

    val availableProviders: List<SignInProvider>
        get() = providers.filter { it.available }.map { it.provider }

    fun canLaunch(provider: SignInProvider): Boolean = availability(provider).available

    /**
     * Third-party sign-in buttons shown in UI:
     * - Production release (`isDebugBuild = false`): ONLY renders providers that are genuinely
     *   available (`serverListed && clientConfigured`), preventing dead/unavailable shell buttons
     *   on Google Play review.
     * - Debug/internal builds (`isDebugBuild = true`): surfaces full readiness diagnostics.
     */
    fun visibleThirdPartyProviders(isDebugBuild: Boolean): List<ProviderAvailability> =
        providers.filter { it.provider.isThirdParty && (isDebugBuild || it.available) }

    /** Always surfaces remaining usable methods (including invite code) as safe fallbacks. */
    fun fallbackOptions(from: SignInProvider): List<SignInProvider> =
        providers.filter { it.provider != from && it.available }.map { it.provider }
}

private val canonicalOrder = listOf(
    SignInProvider.APPLE,
    SignInProvider.GOOGLE,
    SignInProvider.EMAIL,
    SignInProvider.PASSWORD,
    SignInProvider.INVITE,
)

internal fun resolveSignInOptions(
    serverMethods: List<String>,
    discoveryFailed: Boolean = false,
    config: ProviderReadinessConfig = ProviderReadinessConfig(),
): SignInOptionsModel {
    val listed = if (discoveryFailed) emptySet() else serverMethods.toSet()

    fun baseAvailability(provider: SignInProvider): ProviderAvailability {
        if (provider == SignInProvider.INVITE) {
            return ProviderAvailability(provider, serverListed = true, clientConfigured = true, available = true, reason = null)
        }
        val clientReady = !provider.isThirdParty || provider in config.configuredProviders
        if (discoveryFailed) {
            return ProviderAvailability(
                provider = provider,
                serverListed = false,
                clientConfigured = clientReady,
                available = false,
                reason = ProviderUnavailableReason.DISCOVERY_UNAVAILABLE,
            )
        }
        val serverListed = provider.wireName in listed
        if (!serverListed) {
            return ProviderAvailability(
                provider = provider,
                serverListed = false,
                clientConfigured = clientReady,
                available = false,
                reason = ProviderUnavailableReason.SERVER_DISABLED,
            )
        }
        if (!clientReady) {
            val reason = if (provider == SignInProvider.APPLE) {
                ProviderUnavailableReason.PLATFORM_UNSUPPORTED
            } else {
                ProviderUnavailableReason.NOT_CONFIGURED_ON_ANDROID
            }
            return ProviderAvailability(
                provider = provider,
                serverListed = true,
                clientConfigured = false,
                available = false,
                reason = reason,
            )
        }
        return ProviderAvailability(
            provider = provider,
            serverListed = true,
            clientConfigured = true,
            available = true,
            reason = null,
        )
    }

    val initial = canonicalOrder.associateWith(::baseAvailability)
    val appleAvailable = initial.getValue(SignInProvider.APPLE).available
    val resolved = canonicalOrder.map { provider ->
        val current = initial.getValue(provider)
        if (config.enforceAppleWithGoogle && provider == SignInProvider.GOOGLE && current.available && !appleAvailable) {
            current.copy(available = false, reason = ProviderUnavailableReason.PAIRING_REQUIRED)
        } else {
            current
        }
    }
    return SignInOptionsModel(resolved, discoveryFailed)
}
