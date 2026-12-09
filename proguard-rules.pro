# R8 rules for the TalkBack Lite release build.
#
# Conservative baseline: TalkBack's own code is kept whole, because it calls methods by name
# through reflection (ParseTree.addFunction, CompatUtils, preference fragments created with
# Class.forName) and the @UsedByReflection marker has SOURCE retention, so R8 can't see it.
# R8 still shrinks and optimizes the libraries. Narrowing these keeps is later work.
-keep class com.google.android.accessibility.** { *; }
-keep class com.android.talkback.** { *; }
-keep class com.google.android.marvin.** { *; }
-keep class com.android.switchaccess.** { *; }

# JNI (braille/brltty, braille/translate).
-keepclasseswithmembernames,includedescriptorclasses class * {
    native <methods>;
}
-keep @com.google.android.apps.common.proguard.UsedByNative class * { *; }
-keepclassmembers class * {
    @com.google.android.apps.common.proguard.UsedByNative *;
}

# Protobuf lite and Gson read fields reflectively.
-keepclassmembers class * extends com.google.protobuf.GeneratedMessageLite { <fields>; }
-keepattributes Signature, *Annotation*, InnerClasses, EnclosingMethod
