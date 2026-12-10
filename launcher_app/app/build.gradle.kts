plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.google.devtools.ksp")
}

android {
    namespace = "com.yuna.launcher"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.yuna.launcher"
        // Android 16 (API 36) maqsadli, lekin eski qurilmalarda ham ishlashi uchun
        // minimum 26 (Android 8.0).
        minSdk = 26
        targetSdk = 36
        versionCode = 4
        versionName = "1.3"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // Izoh: API kalitlari BuildConfig'ga YOZILMAYDI (prompt 5-bo'lim).
        // Kalit foydalanuvchi tomonidan Sozlamalar > AI Provider'da kiritiladi va
        // EncryptedSharedPreferences'da saqlanadi.
    }

    signingConfigs {
        // Imzo ma'lumotlari FAQAT mahalliy muhitdan olinadi (gradle-muhit),
        // hech qanday parol/kalit repozitoriyga yozilmaydi.
        create("release") {
            val ksFile = providers.gradleProperty("yuna.keystore.file").orNull
                ?: providers.environmentVariable("YUNA_KEYSTORE_FILE").orNull
            if (ksFile != null) {
                storeFile = file(ksFile)
                storePassword = providers.gradleProperty("yuna.keystore.password").orNull
                    ?: providers.environmentVariable("YUNA_KEYSTORE_PASSWORD").orNull
                keyAlias = providers.gradleProperty("yuna.keystore.alias").orNull
                    ?: providers.environmentVariable("YUNA_KEYSTORE_ALIAS").orNull
                keyPassword = providers.gradleProperty("yuna.keystore.keyPassword").orNull
                    ?: providers.environmentVariable("YUNA_KEYSTORE_KEY_PASSWORD").orNull
            }
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            isMinifyEnabled = false
        }
        release {
            // R8 o'chirilgan: hozircha maqsad - Android 16 qurilmasida ishlashini
            // tasdiqlash. Yoqish tartibi README'da (proguard-rules.pro tayyor).
            isMinifyEnabled = false
            isShrinkResources = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            // Kalit berilmasa demo uchun debug kaliti bilan imzolanadi.
            signingConfig = if (providers.gradleProperty("yuna.keystore.file").isPresent ||
                providers.environmentVariable("YUNA_KEYSTORE_FILE").isPresent
            ) signingConfigs.getByName("release") else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }

    sourceSets {
        // MigrationTestHelper sxema JSONlarini androidTest asset'laridan o'qiydi.
        getByName("androidTest").assets.srcDir("$projectDir/schemas")
    }

    lint {
        // Windows + OneDrive muhitida `lintVitalAnalyzeRelease` o'zining
        // migrated-jars faylini qulflab, bazan FileSystemException beradi
        // (build kod xatosi emas). Lint natijalari alohida
        // `:app:lintDebug` buyrug'i bilan olinadi - release APK yig'ilishini
        // shu qulf tufayli buzmaymiz.
        checkReleaseBuilds = false
        abortOnError = false
    }
}

// Room sxema JSONlari (keyingi migratsiyalar uchun referans).
ksp { arg("room.schemaLocation", "$projectDir/schemas") }

// Ovoz profilini tahlil qiluvchi test faylni -Pyuna.wav=... orqali chaqiramiz:
// Gradle JVM'ga tushgan xususiyatni test JVM'ga uzatamiz (aks holda test
// o'zi faylni ko'rmaydi va skayp bo'ladi).
listOf("yuna.wav", "yuna.out", "yuna.imp").forEach { key ->
    (findProperty(key) as String?)?.let { value ->
        tasks.withType<Test>().configureEach { systemProperty(key, value) }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")

    // ---- Coroutines / Flow ----
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")

    // ---- Lifecycle + saved state (process qayta tiklanishida holat) ----
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-savedstate:2.8.7")
    implementation("androidx.savedstate:savedstate-ktx:1.2.1")

    // ---- Room (mahalliy xotira) ----
    implementation("androidx.room:room-runtime:2.6.1")
    implementation("androidx.room:room-ktx:2.6.1")
    ksp("androidx.room:room-compiler:2.6.1")

    // ---- Maxfiy saqlash (API kaliti) ----
    implementation("androidx.security:security-crypto:1.1.0-alpha06")

    // ---- Xavfli amallar uchun biometrik / tizim PIN'i tasdiqi ----
    implementation("androidx.biometric:biometric:1.1.0")

    // ---- Navigatsiya ----
    implementation("androidx.navigation:navigation-compose:2.8.4")

    // ---- Jetpack Compose (BOM orqali mos versiyalar) + Material 3 ----
    implementation(platform("androidx.compose:compose-bom:2024.09.03"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.9.3")
    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")

    // ---- Unit test (JVM, Android'siz mantik) ----
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.8.1")

    // ---- Instrumented test (Compose UI + Room DAO, real qurilma/emulator) ----
    // BOM androidTest konfiguratsiyasiga ham beriladi (aks holda versiyasiz
    // ui-test-junit4.resolveqilmaydi).
    androidTestImplementation(platform("androidx.compose:compose-bom:2024.09.03"))
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.1")
    androidTestImplementation("androidx.test:core:1.6.1")
    androidTestImplementation("androidx.room:room-testing:2.6.1")
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.8.1")
}
