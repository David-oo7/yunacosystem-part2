# R8/Proguard qoidalari (release'da isMinifyEnabled=true bo'lsa kerak bo'ladi).
# Compose va Room reflection'ga tayanadi - quyidagilar ularni himoya qiladi.

# Room: @Entity / @Dao klasslari va generated implementatsiyalar.
-keep class * extends androidx.room.RoomDatabase
-keep @androidx.room.Entity class *
-dontwarn androidx.room.paging.**

# Compose / Material3 ichidagi debug vositalari.
-dontwarn androidx.compose.**
-dontwarn org.jetbrains.annotations.**

# Coroutines debug shim.
-dontwarn kotlinx.coroutines.debug.**

# JSON kodlash/oddiy POJO modellari (domain/model) saqlanadi.
-keep class com.yuna.launcher.domain.model.** { *; }

# API kaliti/sozlamalar uchun EncryptedSharedPreferences ishlatiladi -
# hech qanday maxfiy kalit resurs yoki kod ichida saqlanmaydi.
