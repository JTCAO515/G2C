# Go2China (G2C) Android Google Play MVP — R8 / ProGuard Rules (B110-6)

# Keep line numbers & source file attributes for crash symbolication (uploaded via Play Console mapping.txt).
-keepattributes SourceFile,LineNumberTable,Signature,InnerClasses,EnclosingMethod,RuntimeVisibleAnnotations,*Annotation*

# Protect Gson generic type tokens & reflection serialization.
-keep class com.google.gson.reflect.TypeToken { *; }
-keep class * extends com.google.gson.reflect.TypeToken
-keep class com.google.gson.stream.** { *; }

# Protect all G2C wire/protocol/domain models and sealed hierarchies against destructive R8 renaming.
-keep class cn.go2china.android.journey.** { *; }
-keep class cn.go2china.android.hk.lio.v4.** { *; }
-keep class cn.go2china.android.hk.trips.** { *; }
-keep class cn.go2china.android.hk.commerce.** { *; }
-keep class cn.go2china.android.hk.push.** { *; }
-keep class cn.go2china.android.hk.links.** { *; }
-keep class cn.go2china.android.hk.auth.** { *; }
-keep class cn.go2china.android.hk.me.** { *; }
-keep class cn.go2china.android.hk.core.** { *; }
-keep class cn.go2china.android.i18n.** { *; }

# Preserve all Kotlin enum values() and valueOf(String) used by protocol wire decoders.
-keepclassmembers enum * {
    public static **[] values();
    public static ** valueOf(java.lang.String);
}

# Preserve Android entry points referenced by AndroidManifest.xml and ViewModelProvider.
-keep class cn.go2china.android.HongKongActivity { *; }
-keep class cn.go2china.android.ReminderNotificationReceiver { *; }
-keep class cn.go2china.android.G2CPushReceiver { *; }
-keep class * extends androidx.lifecycle.ViewModel {
    public <init>(...);
}

# Preserve Chrome Custom Tabs service bindings.
-keep class androidx.browser.customtabs.** { *; }

# Strip verbose/debug Android log calls in release builds (prevents accidental runtime log leakage).
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
}
