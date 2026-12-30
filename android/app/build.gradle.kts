import java.io.File

plugins {
    id("com.android.application") version "8.9.2"
    id("org.jetbrains.kotlin.android") version "2.1.21"
    id("org.jetbrains.kotlin.plugin.compose") version "2.1.21"
}

// Explicit local HK variants remain opt-in (-Pg2cHk=true); release is enabled for Google Play MVP & R8 checks.
val hkVariants = listOf("hk", "hkProbe")
val enableHk = providers.gradleProperty("g2cHk").orNull == "true"

// Fail-closed feature switches (injected externally via Gradle properties or env vars; default strictly false).
fun failClosedFlag(propName: String, envName: String): Boolean {
    val raw = providers.gradleProperty(propName).orNull ?: System.getenv(envName)
    return raw.equals("true", ignoreCase = true) || raw == "1"
}

val esimCheckoutEnabled = failClosedFlag("g2cCommerceEsimEnabled", "G2C_COMMERCE_ESIM_ENABLED")
val l1AffiliateEnabled = failClosedFlag("g2cCommerceL1AffiliateEnabled", "G2C_COMMERCE_L1_AFFILIATE_ENABLED")

// External API host injection (strictly allowlisted RFC 1123 subdomains under *.go2china.space).
// Debug/HK uses `g2cApiHost` / `G2C_API_HOST` (default `api-beta.go2china.space`).
// Release uses `g2cReleaseApiHost` / `G2C_RELEASE_API_HOST` (default locked to `api.go2china.space`)
// and fails closed at release task execution if pointed at ANY non-production host (never breaks debug/test tasks).
val allowedApiHostRe = Regex("^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\\.go2china\\.space$")
val injectedDebugApiHost = (providers.gradleProperty("g2cApiHost").orNull ?: System.getenv("G2C_API_HOST"))
    ?.trim()?.lowercase()?.takeIf { it.isNotEmpty() }
if (injectedDebugApiHost != null && !allowedApiHostRe.matches(injectedDebugApiHost)) {
    error("Unsafe G2C_API_HOST '$injectedDebugApiHost': must be a valid *.go2china.space hostname")
}
val defaultDebugApiHost = injectedDebugApiHost ?: "api-beta.go2china.space"

val injectedReleaseApiHost = (providers.gradleProperty("g2cReleaseApiHost").orNull ?: System.getenv("G2C_RELEASE_API_HOST"))
    ?.trim()?.lowercase()?.takeIf { it.isNotEmpty() }
if (injectedReleaseApiHost != null && !allowedApiHostRe.matches(injectedReleaseApiHost)) {
    error("Unsafe G2C_RELEASE_API_HOST '$injectedReleaseApiHost': must be a valid *.go2china.space hostname")
}
val releaseApiHost = injectedReleaseApiHost ?: "api.go2china.space"

// External keystore injection ONLY (zero keystore paths or passwords committed to repository).
// Fail-closed: if ANY signing parameter is set, all 4 MUST be set AND the keystore file MUST exist.
// Leaving all 4 unset allows local/CI keyless R8 verification builds (producing an unsigned release artifact).
val releaseStoreFilePath = providers.gradleProperty("g2cReleaseStoreFile").orNull
    ?: System.getenv("G2C_RELEASE_STORE_FILE")
val releaseStorePassword = providers.gradleProperty("g2cReleaseStorePassword").orNull
    ?: System.getenv("G2C_RELEASE_STORE_PASSWORD")
val releaseKeyAlias = providers.gradleProperty("g2cReleaseKeyAlias").orNull
    ?: System.getenv("G2C_RELEASE_KEY_ALIAS")
val releaseKeyPassword = providers.gradleProperty("g2cReleaseKeyPassword").orNull
    ?: System.getenv("G2C_RELEASE_KEY_PASSWORD")
val releaseSigningEntries = mapOf(
    "g2cReleaseStoreFile / G2C_RELEASE_STORE_FILE" to releaseStoreFilePath,
    "g2cReleaseStorePassword / G2C_RELEASE_STORE_PASSWORD" to releaseStorePassword,
    "g2cReleaseKeyAlias / G2C_RELEASE_KEY_ALIAS" to releaseKeyAlias,
    "g2cReleaseKeyPassword / G2C_RELEASE_KEY_PASSWORD" to releaseKeyPassword,
)
val providedSigningCount = releaseSigningEntries.values.count { !it.isNullOrBlank() }
val hasExternalReleaseSigning = when (providedSigningCount) {
    0 -> false
    releaseSigningEntries.size -> {
        val storeFile = File(requireNotNull(releaseStoreFilePath))
        if (!storeFile.isFile) {
            error("External release signing misconfigured (fail-closed): keystore file does not exist at '$releaseStoreFilePath'")
        }
        val alias = requireNotNull(releaseKeyAlias).trim()
        val storePass = requireNotNull(releaseStorePassword)
        val keyPass = requireNotNull(releaseKeyPassword)
        if (storeFile.name.equals("debug.keystore", ignoreCase = true) ||
            alias.equals("androiddebugkey", ignoreCase = true) ||
            (storePass == "android" && keyPass == "android")
        ) {
            error("Fail-closed: Release build must NEVER be signed with Android debug keystore or androiddebugkey")
        }
        true
    }
    else -> {
        val missing = releaseSigningEntries.filterValues { it.isNullOrBlank() }.keys.joinToString(", ")
        error("External release signing partially configured (fail-closed). Missing required properties/env vars: $missing")
    }
}

val rawVersionCode = (providers.gradleProperty("g2cVersionCode").orNull ?: System.getenv("G2C_ANDROID_VERSION_CODE"))?.trim()
val resolvedVersionCode = if (rawVersionCode.isNullOrEmpty()) {
    1
} else {
    val parsed = rawVersionCode.toIntOrNull()
    if (parsed == null || parsed < 1) {
        error("Unsafe G2C_ANDROID_VERSION_CODE '$rawVersionCode': must be a positive integer >= 1")
    }
    parsed
}
val allowedVersionNameRe = Regex("^[0-9]+\\.[0-9]+\\.[0-9]+(-[a-zA-Z0-9.-]+)?$")
val rawVersionName = (providers.gradleProperty("g2cVersionName").orNull ?: System.getenv("G2C_ANDROID_VERSION_NAME"))?.trim()
val resolvedVersionName = if (rawVersionName.isNullOrEmpty()) {
    "1.0.0-mvp"
} else {
    if (!allowedVersionNameRe.matches(rawVersionName)) {
        error("Unsafe G2C_ANDROID_VERSION_NAME '$rawVersionName': must match semver X.Y.Z[-label]")
    }
    rawVersionName
}

val probeExamples by tasks.registering(Sync::class) {
    from("src/debug/resources") { include("journey.json", "lio-examples.json") }
    from(rootProject.file("../contracts/message")) {
        include("lio-trip-history-examples.4.json", "lio-place-check-examples.1.json")
    }
    into(layout.buildDirectory.dir("generated/probeExamples"))
}

// Shared golden contract fixtures (read-only copy from repository contracts/ui/ onto JVM test classpath).
val contractGoldenFixtures by tasks.registering(Sync::class) {
    from(rootProject.file("../contracts/ui")) {
        include(
            "AnswerBlock-v2.schema.json",
            "AnswerBlock-v2.examples.json",
            "android-mvp-golden-alignment.v1.json",
        )
        into("contracts/ui")
    }
    into(layout.buildDirectory.dir("generated/contractGoldenFixtures"))
}

android {
    namespace = "cn.go2china.android"
    compileSdk = 36
    defaultConfig {
        applicationId = "cn.go2china.android.sandbox"
        minSdk = 26
        targetSdk = 36
        versionCode = resolvedVersionCode
        versionName = resolvedVersionName
        buildConfigField("boolean", "G2C_COMMERCE_ESIM_ENABLED", esimCheckoutEnabled.toString())
        buildConfigField("boolean", "G2C_COMMERCE_L1_AFFILIATE_ENABLED", l1AffiliateEnabled.toString())
        buildConfigField("String", "G2C_API_HOST", "\"$defaultDebugApiHost\"")
    }

    signingConfigs {
        if (hasExternalReleaseSigning) {
            create("externalRelease") {
                storeFile = File(requireNotNull(releaseStoreFilePath))
                storePassword = releaseStorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = true
            isShrinkResources = true
            isDebuggable = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
            // Unsigned release APK/AAB is produced safely when no external keystore env vars are injected.
            signingConfig = if (hasExternalReleaseSigning) signingConfigs.getByName("externalRelease") else null
            buildConfigField("String", "G2C_API_HOST", "\"$releaseApiHost\"")
        }
        for (name in hkVariants) {
            create(name) {
                initWith(getByName("debug"))
                applicationIdSuffix = if (name == "hk") ".hk" else ".hkprobe"
                matchingFallbacks += "debug"
            }
        }
    }

    // Production release inherits the native Jetpack Compose 4-Tab HK shell (never the offline Beijing sandbox).
    val releaseModules = listOf("trips", "tools", "me", "lio", "auth", "core")
    sourceSets.getByName("release").java.apply {
        srcDir("src/hkShared/kotlin")
        srcDir("src/hk/kotlin")
        releaseModules.forEach { srcDir("src/debug/kotlin/cn/go2china/android/hk/$it") }
    }
    sourceSets.getByName("testRelease").resources.srcDir("src/debug/resources")

    for (name in hkVariants) {
        val modules = listOf("trips", "tools", "me", "lio") +
            if (name == "hk") listOf("auth", "core") else listOf("auth/welcome")
        sourceSets.getByName(name).java.apply {
            srcDir("src/hkShared/kotlin")
            modules.forEach { srcDir("src/debug/kotlin/cn/go2china/android/hk/$it") }
        }
    }
    // The shared protocol tests need the sample and golden contracts on the test classpath only.
    sourceSets.getByName("test").resources.srcDir(contractGoldenFixtures)
    sourceSets.getByName("testHk").resources.srcDir("src/debug/resources")
    sourceSets.getByName("hkProbe").resources.srcDir(probeExamples)
    // Exercise auth tests on the JVM without shipping auth/HTTPS code in hkProbe.
    for (module in listOf("auth", "core")) {
        sourceSets.getByName("testHkProbe").java.apply {
            srcDir("src/debug/kotlin/cn/go2china/android/hk/$module")
            exclude("welcome/**")
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

androidComponents {
    hkVariants.forEach { name ->
        beforeVariants(selector().withBuildType(name)) { it.enable = enableHk }
    }
    onVariants(selector().withBuildType("release")) { variant ->
        variant.applicationId.set("space.go2china.app")
    }
}

dependencies {
    implementation("com.google.code.gson:gson:2.11.0")
    implementation("androidx.browser:browser:1.8.0")
    implementation(platform("androidx.compose:compose-bom:2025.05.01"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    testImplementation("junit:junit:4.13.2")
}

val lioArtwork by tasks.registering(Sync::class) {
    from(rootProject.file("../digital-assets/lio-motion/2026-12-08/lio-idle-still.png"))
    into(layout.buildDirectory.dir("generated/lio/res/drawable-nodpi"))
    rename { "lio_idle.png" }
}
android.sourceSets["debug"].res.srcDir(layout.buildDirectory.dir("generated/lio/res"))
tasks.named("preBuild") { dependsOn(lioArtwork, contractGoldenFixtures) }
tasks.matching { it.name.matches(Regex("^(pre|assemble|bundle|package|compile|test).*Release.*$")) }.configureEach {
    doFirst {
        if (releaseApiHost != "api.go2china.space") {
            error("Fail-closed: Release build must target api.go2china.space, got '$releaseApiHost'")
        }
    }
}
tasks.matching { it.name == "preHkProbeBuild" }.configureEach { dependsOn(probeExamples) }
