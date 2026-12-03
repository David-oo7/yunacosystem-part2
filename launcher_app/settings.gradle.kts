// Yuna Launcher - Android 16 (API 36) uchun alohida Gradle loyihasi.
// android_app (companion) bilan aralashmaslik uchun mustaqil build.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "YunaLauncher"
include(":app")
