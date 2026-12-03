package com.yuna.launcher.domain.model

/**
 * Hujjat turi. Telefon xotirasidan Word/Excel/PDF/PowerPoint fayllarini
 * qidirish uchun ishlatiladi (Android bog'liqligi yo'q - JVM testga mos).
 */
enum class DocKind { WORD, EXCEL, PDF, PRESENTATION, ALL }

/**
 * MediaStore orqali topilgan hujjat. [uri] `content://...` satr ko'rinishida
 * saqlanadi (Android Uri emas) - shunda platforma qatlami almashtirilsa ham
 * domain/testlar toza qoladi.
 */
data class DocFile(
    val name: String,
    val uri: String,
    val mime: String,
    val sizeBytes: Long,
    val lastModified: Long,
)
