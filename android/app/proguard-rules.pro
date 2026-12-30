# Go2China (G2C) Android Google Play MVP — R8 / ProGuard Rules (B110-6 / B113-C)

# Keep line numbers, source files, generic signatures, and annotations for crash symbolication (Play Console mapping.txt).
-keepattributes SourceFile,LineNumberTable,Signature,InnerClasses,EnclosingMethod,RuntimeVisibleAnnotations,*Annotation*

# Protect Gson TypeToken, streaming parser, annotations, and any @SerializedName fields.
-keep class com.google.gson.reflect.TypeToken { *; }
-keep class * extends com.google.gson.reflect.TypeToken
-keep class com.google.gson.stream.** { *; }
-keep class com.google.gson.annotations.** { *; }
-keep class com.google.gson.JsonElement { *; }
-keep class * extends com.google.gson.JsonElement { *; }
-keepclassmembers class * {
    @com.google.gson.annotations.SerializedName <fields>;
}

# Preserve explicitly annotated @Keep models / entry points without exempting entire packages from R8 obfuscation.
-keep @androidx.annotation.Keep class * { *; }
-keepclassmembers class * {
    @androidx.annotation.Keep *;
}

# Preserve Kotlin enum values() and valueOf(String) used by protocol wire decoders and Gson/storage codecs.
-keepclassmembers enum * {
    public static **[] values();
    public static ** valueOf(java.lang.String);
}

# Preserve protocol DTO classes, fields & constructors under R8 Full Mode for v4 AnswerBlock.v2,
# blocks.1, ShowCard, Commerce, eSIM, Push, Offline Cleanup, and Reminders.
-keep class cn.go2china.android.hk.lio.v4.AnswerBlockV2* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.NeutralPlaceCandidate {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.LioV4* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.LioBlocks1* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.Blocks1* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.trips.PublicShowCard {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.trips.BrightFaceShowCard {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.trips.ReminderDeepLink {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.trips.ScheduledReminder {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.EsimPlanQuote {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.EsimFeatureConfig {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.EsimPreflightChecklist {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.EsimLpaParser$LpaPayload {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.L1AttributionConfig {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.L1PartnerSpec {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.OfficialVenueUrlRule {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.commerce.TripPassEntitlementSummary {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.me.OfflineCleanupReport {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.me.PlayDataSafety* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.LioV4Cursor* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.LioV4Snapshot* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.lio.v4.LioV4Turn* {
    <fields>;
    <init>(...);
}
-keep class cn.go2china.android.hk.push.PushNotificationMessage {
    <fields>;
    <init>(...);
}

# Preserve AndroidManifest.xml entry points, FileProvider, Chrome Custom Tabs bindings, and ViewModel constructors.
-keep class cn.go2china.android.HongKongActivity { <init>(...); }
-keep class cn.go2china.android.ReminderNotificationReceiver { <init>(...); }
-keep class cn.go2china.android.G2CPushReceiver { <init>(...); }
-keep class androidx.core.content.FileProvider { *; }
-keep class androidx.browser.customtabs.** { *; }
-keep class * extends androidx.lifecycle.ViewModel {
    public <init>(...);
}

# Strip verbose/debug/info Android log calls in release builds (prevents accidental runtime PII/token log leakage).
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
    public static int i(...);
}
