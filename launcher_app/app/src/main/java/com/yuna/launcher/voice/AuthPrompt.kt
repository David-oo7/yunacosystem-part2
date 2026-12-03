package com.yuna.launcher.voice

import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_WEAK
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity

/**
 * QO'SHIMCHA TASDIQ (biometrik yoki telefon PIN'i) - xavfli amallar uchun.
 *
 * Nima uchun kerak: ovozni tanish HECH QACHON yagona xavfsizlik vositasi emas.
 * Oldindan yozib olingan audio (replay) yoki ovozga taqlid bu qatlamdan o'ta
 * olmaydi - chunki bu yerda telefon qulfining o'zi (BIOMETRIC_STRONG) yoki
 * tizim PIN'i/paroli (DEVICE_CREDENTIAL) so'raladi.
 *
 * Telefonda biometrik ham, PIN ham bo'lmasa - [isAvailable] false va xavfli
 * amal BAJARILMAYDI (imkoniyat bo'lmasa "yo'q" deb hisoblaymiz, ruxsat
 * bermaymiz).
 */
object AuthPrompt {

    private const val ALLOWED = BIOMETRIC_STRONG or DEVICE_CREDENTIAL

    /** Qulf ekranidagi yuz skani: FAQAT biometrik (yuz/barmoq), PIN aralashtirilmaydi. */
    private const val BIOMETRIC_ONLY = BIOMETRIC_STRONG or BIOMETRIC_WEAK

    /** Compose'dagi kontekst FragmentActivity bo'lmasa ko'rsatiladigan matn. */
    const val NO_ACTIVITY_TEXT =
        "Bu ekran tasdiq oynasini ocha olmaydi - xavfli amallar bajarilmaydi"

    fun isAvailable(activity: FragmentActivity): Boolean = runCatching {
        BiometricManager.from(activity).canAuthenticate(ALLOWED) ==
            BiometricManager.BIOMETRIC_SUCCESS
    }.getOrDefault(false)

    /** UI'da ko'rsatish uchun sabab matni. */
    fun statusText(activity: FragmentActivity): String = when {
        isAvailable(activity) -> "Qo'shimcha tasdiq mavjud (biometrik yoki telefon PIN'i)"
        else -> "Telefonda biometrik yoki PIN qulf SOZLANMAGAN - xavfli amallar bloklanadi"
    }

    /** Telefonda yuz/barmoq biometrigi SOZLANGANMI (qulf ekrani skani uchun). */
    fun hasBiometric(activity: FragmentActivity): Boolean = runCatching {
        BiometricManager.from(activity).canAuthenticate(BIOMETRIC_ONLY) ==
            BiometricManager.BIOMETRIC_SUCCESS
    }.getOrDefault(false)

    /**
     * Qulf ekrani uchun FAQAT biometrik (yuz) tekshiruvi - tizim telefonda
     * sozlangan yuz ochish oynasini ko'rsatadi. DEVICE_CREDENTIAL ruxsat
     * etilmagani uchun manfiy tugma shart (u bizning PIN klaviaturamizga
     * qaytaradi). [onResult]: true - yuz tasdiqlandi; false - bekor/urinish
     * yutilmadi (asosiy oqimda chaqiriladi).
     */
    fun authenticateBiometric(
        activity: FragmentActivity,
        title: String,
        subtitle: String,
        negativeText: String,
        onResult: (Boolean) -> Unit,
    ) {
        if (!hasBiometric(activity)) {
            onResult(false)
            return
        }
        val executor = ContextCompat.getMainExecutor(activity)
        val prompt = BiometricPrompt(
            activity, executor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    onResult(true)
                }

                override fun onAuthenticationError(code: Int, message: CharSequence) {
                    // Bekor qilish / biometrik topilmadi - qulf ekrani PIN'ga qaytadi.
                    onResult(false)
                }

                override fun onAuthenticationFailed() {
                    // Bitta urinish yomon o'tdi - tizim oynasi ochiq, davom etadi.
                }
            },
        )
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle(title)
            .setSubtitle(subtitle)
            .setNegativeButtonText(negativeText)
            .setAllowedAuthenticators(BIOMETRIC_ONLY)
            .build()
        runCatching { prompt.authenticate(info) }.onFailure { onResult(false) }
    }

    /**
     * @param onResult true - tasdiqlandi (amal bajariladi), false - bekor
     * qilindi/yaroqsiz. Callback asosiy oqimda chaqiriladi.
     */
    fun authenticate(
        activity: FragmentActivity,
        title: String,
        subtitle: String,
        onResult: (Boolean) -> Unit,
    ) {
        if (!isAvailable(activity)) {
            onResult(false)
            return
        }
        val executor = ContextCompat.getMainExecutor(activity)
        val prompt = BiometricPrompt(
            activity, executor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    SpeakerSession.markVerifiedByDevice()
                    onResult(true)
                }

                override fun onAuthenticationError(code: Int, message: CharSequence) {
                    // BEKOR QILISH xabari - alohida holat, "tasdiq yo'q".
                    onResult(false)
                }

                override fun onAuthenticationFailed() {
                    // Bitta urinish yomon o'tdi - oynacha ochiq, tugatmaymiz.
                }
            },
        )
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle(title)
            .setSubtitle(subtitle)
            .setDescription("Bu amal telefon qulfi bilan tasdiqlanishi kerak")
            // DEVICE_CREDENTIAL ruxsat etilganda Android "Bekor qilish"
            // tugmasini taqiqlaydi - shu sababli setNegativeButtonText ishlatilmaydi.
            .setAllowedAuthenticators(ALLOWED)
            .build()
        runCatching { prompt.authenticate(info) }.onFailure { onResult(false) }
    }
}
