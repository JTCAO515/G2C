plugins {
    id("com.android.application") version "8.9.2"
    id("org.jetbrains.kotlin.android") version "2.1.21"
    id("org.jetbrains.kotlin.plugin.compose") version "2.1.21"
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
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

androidComponents {
    beforeVariants(selector().withBuildType("release")) { it.enable = false }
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
