package cn.go2china.android.hk.auth

import org.junit.Assert.*
import org.junit.Test

class SignInProvidersTest {
    @Test fun defaultBuildKeepsThirdPartyProvidersDisabledEvenWhenServerListsThem() {
        val model = resolveSignInOptions(
            serverMethods = listOf("apple", "google", "email", "password"),
            discoveryFailed = false,
            config = ProviderReadinessConfig(),
        )
        assertEquals(
            listOf(SignInProvider.EMAIL, SignInProvider.PASSWORD, SignInProvider.INVITE),
            model.availableProviders,
        )
        val apple = model.availability(SignInProvider.APPLE)
        assertFalse(apple.available)
        assertTrue(apple.serverListed)
        assertFalse(apple.clientConfigured)
        assertEquals(ProviderUnavailableReason.PLATFORM_UNSUPPORTED, apple.reason)

        val google = model.availability(SignInProvider.GOOGLE)
        assertFalse(google.available)
        assertTrue(google.serverListed)
        assertFalse(google.clientConfigured)
        assertEquals(ProviderUnavailableReason.NOT_CONFIGURED_ON_ANDROID, google.reason)

        assertEquals(
            listOf(SignInProvider.EMAIL, SignInProvider.PASSWORD, SignInProvider.INVITE),
            model.fallbackOptions(SignInProvider.GOOGLE),
        )
        assertFalse(model.canLaunch(SignInProvider.GOOGLE))
        assertFalse(model.canLaunch(SignInProvider.APPLE))
        assertTrue(model.canLaunch(SignInProvider.INVITE))
    }

    @Test fun serverDisabledAndDiscoveryFailureExposeHonestReasonsAndFallbacks() {
        val off = resolveSignInOptions(serverMethods = emptyList(), discoveryFailed = false)
        assertEquals(listOf(SignInProvider.INVITE), off.availableProviders)
        assertEquals(ProviderUnavailableReason.SERVER_DISABLED, off.availability(SignInProvider.EMAIL).reason)
        assertEquals(ProviderUnavailableReason.SERVER_DISABLED, off.availability(SignInProvider.PASSWORD).reason)
        assertEquals(ProviderUnavailableReason.SERVER_DISABLED, off.availability(SignInProvider.GOOGLE).reason)
        assertEquals(ProviderUnavailableReason.SERVER_DISABLED, off.availability(SignInProvider.APPLE).reason)
        assertEquals(listOf(SignInProvider.INVITE), off.fallbackOptions(SignInProvider.EMAIL))

        val failed = resolveSignInOptions(
            serverMethods = listOf("email", "password", "google"),
            discoveryFailed = true,
            config = ProviderReadinessConfig(configuredProviders = setOf(SignInProvider.GOOGLE)),
        )
        assertTrue(failed.discoveryFailed)
        assertEquals(listOf(SignInProvider.INVITE), failed.availableProviders)
        assertEquals(ProviderUnavailableReason.DISCOVERY_UNAVAILABLE, failed.availability(SignInProvider.GOOGLE).reason)
        assertEquals(ProviderUnavailableReason.DISCOVERY_UNAVAILABLE, failed.availability(SignInProvider.EMAIL).reason)
    }

    @Test fun enforceAppleWithGoogleBlocksGoogleUntilAppleIsReady() {
        val blocked = resolveSignInOptions(
            serverMethods = listOf("google", "email", "password"),
            discoveryFailed = false,
            config = ProviderReadinessConfig(
                configuredProviders = setOf(SignInProvider.GOOGLE),
                enforceAppleWithGoogle = true,
            ),
        )
        val google = blocked.availability(SignInProvider.GOOGLE)
        assertFalse(google.available)
        assertEquals(ProviderUnavailableReason.PAIRING_REQUIRED, google.reason)

        val unblocked = resolveSignInOptions(
            serverMethods = listOf("apple", "google", "email"),
            discoveryFailed = false,
            config = ProviderReadinessConfig(
                configuredProviders = setOf(SignInProvider.APPLE, SignInProvider.GOOGLE),
                enforceAppleWithGoogle = true,
            ),
        )
        assertTrue(unblocked.availability(SignInProvider.APPLE).available)
        assertTrue(unblocked.availability(SignInProvider.GOOGLE).available)
        assertFalse(unblocked.availability(SignInProvider.PASSWORD).available)
    }

    @Test fun configuredThirdPartyProviderRequiresBothServerListingAndClientAdapter() {
        val serverMissingGoogle = resolveSignInOptions(
            serverMethods = listOf("email"),
            config = ProviderReadinessConfig(configuredProviders = setOf(SignInProvider.GOOGLE)),
        )
        assertFalse(serverMissingGoogle.availability(SignInProvider.GOOGLE).available)
        assertEquals(
            ProviderUnavailableReason.SERVER_DISABLED,
            serverMissingGoogle.availability(SignInProvider.GOOGLE).reason,
        )
    }

    @Test fun providerUnavailableReasonCopyIsBilingualAndNeverClaimsSuccess() {
        val allReasons = listOf(
            ProviderAvailability(SignInProvider.GOOGLE, false, false, false, ProviderUnavailableReason.DISCOVERY_UNAVAILABLE),
            ProviderAvailability(SignInProvider.GOOGLE, false, false, false, ProviderUnavailableReason.SERVER_DISABLED),
            ProviderAvailability(SignInProvider.GOOGLE, true, false, false, ProviderUnavailableReason.NOT_CONFIGURED_ON_ANDROID),
            ProviderAvailability(SignInProvider.APPLE, true, false, false, ProviderUnavailableReason.PLATFORM_UNSUPPORTED),
            ProviderAvailability(SignInProvider.GOOGLE, true, true, false, ProviderUnavailableReason.PAIRING_REQUIRED),
        )
        for (item in allReasons) {
            val en = checkNotNull(item.reasonCopy("en"))
            val zh = checkNotNull(item.reasonCopy("zh"))
            assertNotEquals(en, zh)
            assertFalse(en.lowercase().contains("signed in"))
            assertFalse(zh.contains("已登录"))
        }
        assertNull(ProviderAvailability(SignInProvider.INVITE, true, true, true, null).reasonCopy("en"))
    }

    @Test fun releaseBuildHidesUnconfiguredThirdPartyProvidersAndShowsConfiguredOnes() {
        val unconfigured = resolveSignInOptions(
            serverMethods = listOf("apple", "google", "email", "password"),
            discoveryFailed = false,
            config = ProviderReadinessConfig(configuredProviders = emptySet(), enforceAppleWithGoogle = false),
        )
        assertTrue(
            "Release UI must never render dead/unavailable third-party sign-in buttons",
            unconfigured.visibleThirdPartyProviders(isDebugBuild = false).isEmpty(),
        )
        assertEquals(2, unconfigured.visibleThirdPartyProviders(isDebugBuild = true).size)

        val googleReady = resolveSignInOptions(
            serverMethods = listOf("google", "email", "password"),
            discoveryFailed = false,
            config = ProviderReadinessConfig(configuredProviders = setOf(SignInProvider.GOOGLE), enforceAppleWithGoogle = false),
        )
        assertEquals(
            listOf(SignInProvider.GOOGLE),
            googleReady.visibleThirdPartyProviders(isDebugBuild = false).map { it.provider },
        )
    }
}
