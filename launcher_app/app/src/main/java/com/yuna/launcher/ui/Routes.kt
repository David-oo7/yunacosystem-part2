package com.yuna.launcher.ui

/** NavHost yo'nalishlari (holat saqlanishi uchun string konstantalar). */
object Routes {
    const val ONBOARDING = "onboarding"
    const val LOCK = "lock"
    const val HOME = "home"
    const val CHAT = "chat"
    const val SETTINGS = "settings"

    // Sozlamaning 7 bo'limi (prompt 9-bo'lim: 10 ta ekran ro'yxati).
    const val SET_CHARACTER = "settings/character"
    const val SET_WALLPAPER = "settings/wallpaper"
    const val SET_AI = "settings/ai"
    const val SET_VOICE = "settings/voice"
    const val SET_REMINDERS = "settings/reminders"
    const val SET_PRIVACY = "settings/privacy"
    const val SET_ABOUT = "settings/about"

    val SETTINGS_TABS = listOf(
        SET_CHARACTER to "Qahramon",
        SET_WALLPAPER to "Fon",
        SET_AI to "AI provayder",
        SET_VOICE to "Ovoz",
        SET_REMINDERS to "Eslatmalar",
        SET_PRIVACY to "Maxfiylik",
        SET_ABOUT to "Haqida",
    )
}
