# Go2China (G2C) Android Google Play MVP — R8 / ProGuard Rules (B110-6)

# Keep line numbers & source file attributes for crash symbolication (uploaded via Play Console mapping.txt).
-keepattributes SourceFile,LineNumberTable,Signature,InnerClasses,EnclosingMethod,RuntimeVisibleAnnotations,*Annotation*

# Protect Gson TypeToken, streaming parser, and any @SerializedName fields (all G2C wire codecs use explicit JsonObject parsing).
-keep class com.google.gson.reflect.TypeToken { *; }
-keep class * extends com.google.gson.reflect.TypeToken
-keep class com.google.gson.stream.** { *; }
-keepclassmembers class * {
    @com.google.gson.annotations.SerializedName <fields>;
}

# Preserve explicitly annotated @Keep models / entry points without exempting entire packages from R8 obfuscation.
-keep @androidx.annotation.Keep class * { *; }
-keepclassmembers class * {
    @androidx.annotation.Keep *;
}

# Preserve Kotlin enum values() and valueOf(String) used by protocol wire decoders.
-keepclassmembers enum * {
    public static **[] values();
    public static ** valueOf(java.lang.String);
}

# Preserve AndroidManifest.xml entry points and ViewModel constructors.
-keep class cn.go2china.android.HongKongActivity { <init>(...); }
-keep class cn.go2china.android.ReminderNotificationReceiver { <init>(...); }
-keep class cn.go2china.android.G2CPushReceiver { <init>(...); }
-keep class * extends androidx.lifecycle.ViewModel {
    public <init>(...);
}

# Strip verbose/debug Android log calls in release builds (prevents accidental runtime log leakage).
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
}
