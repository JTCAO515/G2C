plugins {
    id("com.android.application") version "8.9.2"
    id("org.jetbrains.kotlin.android") version "2.1.21"
    id("org.jetbrains.kotlin.plugin.compose") version "2.1.21"
}

// Explicit local builds only. Neither HK variant inherits offline debug sources.
val hkVariants = listOf("hk", "hkProbe")
val enableHk = providers.gradleProperty("g2cHk").orNull == "true"

val probeExamples by tasks.registering(Sync::class) {
    from("src/debug/resources") { include("journey.json", "lio-examples.json") }
    from(rootProject.file("../contracts/message")) {
        include("lio-trip-history-examples.4.json", "lio-place-check-examples.1.json")
    }
    into(layout.buildDirectory.dir("generated/probeExamples"))
}

android {
    namespace = "cn.go2china.android"
    compileSdk = 35
    defaultConfig {
        applicationId = "cn.go2china.android.sandbox"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1-dev"
    }
    for (name in hkVariants) {
        buildTypes.create(name) {
            initWith(buildTypes.getByName("debug"))
            applicationIdSuffix = if (name == "hk") ".hk" else ".hkprobe"
            matchingFallbacks += "debug"
        }
        val modules = listOf("trips", "tools", "me", "lio") +
            if (name == "hk") listOf("auth", "core") else listOf("auth/welcome")
        sourceSets.getByName(name).java.apply {
            srcDir("src/hkShared/kotlin")
            modules.forEach { srcDir("src/debug/kotlin/cn/go2china/android/hk/$it") }
        }
    }
    // The shared protocol tests need the sample on the test classpath only.
    sourceSets.getByName("testHk").resources.srcDir("src/debug/resources")
    sourceSets.getByName("hkProbe").resources.srcDir(probeExamples)
    // Exercise auth tests on the JVM without shipping auth/HTTPS code in hkProbe.
    for (module in listOf("auth", "core")) {
        sourceSets.getByName("testHkProbe").java.apply {
            srcDir("src/debug/kotlin/cn/go2china/android/hk/$module")
            exclude("welcome/**")
        }
    }
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

androidComponents {
    hkVariants.forEach { name ->
        beforeVariants(selector().withBuildType(name)) { it.enable = enableHk }
    }
    beforeVariants(selector().withBuildType("release")) { it.enable = false }
}

hkVariants.forEach { name ->
    configurations.named("${name}Implementation") {
        extendsFrom(configurations.getByName("debugImplementation"))
    }
}

dependencies {
    implementation("com.google.code.gson:gson:2.11.0")
    debugImplementation(platform("androidx.compose:compose-bom:2025.05.01"))
    debugImplementation("androidx.activity:activity-compose:1.10.1")
    debugImplementation("androidx.compose.material3:material3")
    debugImplementation("androidx.compose.material:material-icons-core")
    testImplementation("junit:junit:4.13.2")
}

val lioArtwork by tasks.registering(Sync::class) {
    from(rootProject.file("../digital-assets/lio-motion/2026-12-08/lio-idle-still.png"))
    into(layout.buildDirectory.dir("generated/lio/res/drawable-nodpi"))
    rename { "lio_idle.png" }
}
android.sourceSets["debug"].res.srcDir(layout.buildDirectory.dir("generated/lio/res"))
tasks.named("preBuild") { dependsOn(lioArtwork) }
tasks.matching { it.name == "preHkProbeBuild" }.configureEach { dependsOn(probeExamples) }
