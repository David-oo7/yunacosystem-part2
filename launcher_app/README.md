# Yuna Launcher

Android 16 (compileSdk/targetSdk = 36) uchun mo'ljallangan, 2D anime qahramonli
**haqiqiy HOME** AI launcher. Paket nomi: `com.yuna.launcher`.

Bu papka (`launcher_app/`) Aelira loyihasidagi `android_app/`
(`com.aelira.companion`) bilan bog'liq bo'lmagan **mustaqil Gradle loyihasi**.

---

## 1. Hozirgi holat (2026-10-26)

| Band | Holat |
|---|---|
| Kod yozilgan (34 ta `.kt`, 10 ekran, AI/ovoq/qahramon qatlamlari) | TAYYOR |
| `:app:assembleDebug` | **BUILD SUCCESSFUL** |
| `:app:assembleRelease` | **BUILD SUCCESSFUL** (debug kaliti bilan imzolangan) |
| `:app:testDebugUnitTest` (JVM unit testlar) | **88 ta test, 0 failure** (ovoz DSP/gate/codec qo'shildi) |
| `:app:assembleDebugAndroidTest` (instrumented testlarni kompilyatsiya) | **BUILD SUCCESSFUL** |
| `:app:lintDebug` (statik tekshiruv) | **0 error** (72 ogohlantirish: resource/versiya) |
| **Haqiqiy Android 16 telefonida** (`:app:connectedDebugAndroidTest`) | **18 ta test: 0 failure, 0 skipped** |
| Qo'llab-quvvatlash: bosh ekran, drawer, qidiruv, chat, IME, tizim devori | **Telefonda ko'z bilan tasdiqlandi** |
| Qahramon vizuali = laptopdagi kampanion (shaffof PNG kadrlar, devor ko'rinadi) | **Telefonda skrinshot bilan tasdiqlandi** |
| Animatsiya silliqligi (graphicsLayer, har vsync'da yangilanadi) | **O'lchandi: ~122 kadr/s, 0 janky frame** |
| Onlayn AI (Groq) kalit `.env`'dan seed orqali | **Telefonda tasdiqlandi ("Bog'landi: OK")** |
| Ovozli javob: Edge TTS `uz-UZ-MadinaNeural` (onlayn, o'zbek) | **Telefonda tasdiqlandi: logcat'da sintez + mp3 ijro qilindi** |
| Qahramon joylashuvi (yuqorida/markazda/pastda) sozlamadan o'zgartiriladi | **Telefonda tasdiqlandi: "Yuqorida" bosildi, qahramon soat ostiga o'tdi, qayta ochilganda ham saqlandi** |
| Mahalliy eslatmalar (AlarmManager, internetsiz, reboot'dan keyin tiklanadi) | **Telefonda to'liq tasdiqlandi: alarm ro'yxatdan o'tdi va bildirishnoma o'z vaqtida otildi** |
| Ovozli/matnli eslatma (o'zbekcha: "N daqiqadan keyin ... eslat") | **Telefonda tasdiqlandi: chat orqali eslatma yaratildi, 18:53 da bildirishnoma otildi** |
| HOME ro'li + Home tugmasida bosh ekranga qaytish | **Telefonda tasdiqlandi** |
| Ovoz profili (shovqin+VAD+ovoz tanish+kelishim) va 8 tugmali bo'lim | **Kod + JVM testlar tayyor; APK yig'ildi. QURILMA TASHLANMADI** (telefon hozir ulanmagan - `adb devices` bo'sh) |

Sinov qurilmasi: **Infinix X6873, Android 16 (SDK 36)**, 1224x2720 / 480dpi.
Bajarilgan instrumented testlar: `RoomPersistenceTest` (6 - yangi
`remindersCrudAndPositionPersist` bilan), `HomeIntentTest` (4),
`LauncherUiTest` (5 - 1/3/4/11/12 ssenariylar), `VoicePermissionDeniedTest` (3 -
mikrofon ruxsati berilganligi uchun dastlab `skipped`, keyin ruxsat bilan qayta
o'tdi).

Telefonda qo'l bilan sinovda ishlayotgani tasdiqlandi: onboarding (ism
kiritildi), bosh ekranda soat/sana/ism, tizim devori `windowShowWallpaper`
orqali ko'rindi, drawer'da **127 ta ilova** (`<queries>` orqali,
QUERY_ALL_PACKAGES'siz), qidiruv, suhbat ekrani va oflayn qoidalar javobi,
IME bilan edge-to-edge siqilishi, suhbat tarixi saqlanishi.

Shu sinovda **haqiqiy nuqson topilib tuzatildi**: `VoiceManager.listenOnce()`da
taym-aut yo'q edi - Infinix/Transsion STT dvigateli `onResults`/`onError`
umuman chaqirmasa, `listening=true` abadiy qotib, mikrofon tugmali qizil
turib qolardi (skrinshotda kuzatildi). Endi 12 soniyalik `withTimeoutOrNull`
bor va holat har qanday yo'lda yopiladi.

Ikkinchi nuqson ham topilib tuzatildi: launcher `singleTask` bo'lgani uchun
Home tugmasi/gestures `onNewIntent` chaqiradi, lekin u boshqarilmagan -
Sozlamalar ekrani ochiq holda Home bosilsa ekran yopilmas edi. Endi
`LauncherActivity.onNewIntent` -> `returnToHomeScreen()` drawer'ni yopadi va
navigatsiyani `Routes.HOME`ga qaytaradi (`test12` bilan qoplangan).

Yig'ilgan APK fayllari (repo tashqarisida, `.gitignore`'da):

```
launcher_app/app/build/outputs/apk/debug/app-debug.apk          (20.5 MB)
launcher_app/app/build/outputs/apk/release/app-release.apk      (14.2 MB)
launcher_app/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk (1.1 MB)
```

Ishlatuvchi qulayligi uchun nusxalari loyiha tam (root) papkasiga ham ko'chirildi
(`.gitignore` orqali commit qilinmaydi):
`YunaLauncher_v1.0_debug.apk` va `YunaLauncher_v1.0_release_debugsigned.apk`.

> **Muhim:** release APK `Android Debug` sertifikati bilan imzolangan - chunki
> `yuna.keystore.*` kalitlari berilmagan. U telefonda ISHLAYDI, lekin
> doimiy (Play/upgrade) imzo emas. Rasmiy imzo uchun 5-bo'limni o'qing.

---

## 2. Ish muhiti va talablar

* JDK 17 (`C:\Program Files\Eclipse Adoptium\jdk-17.0.20.101-hotspot`)
* Gradle **8.14.3** - wrapper yaratilgan: `gradlew.bat` / `gradle/wrapper/*`
* Android SDK Platform **36** + Build-Tools (`local.properties` ichidagi `sdk.dir`)
* AGP 8.11.0, Kotlin 2.1.20, KSP 2.1.20-1.0.32, Compose BOM 2024.09.03,
  Material 3 (compose `material3`), Room 2.6.1, Navigation Compose 2.8.4,
  `androidx.security:security-crypto:1.1.0-alpha06` (EncryptedSharedPreferences),
  `androidx.biometric:biometric:1.1.0` (xavfli amallar uchun qo'shimcha tasdiq)
* Ovoz DSP (shovqin/VAD/sifat) va ovoz tanish - **qo'shimcha ML kutubxonasiz,
  sof Kotlin**: qurilmaga model yuklamaslik uchun va APK kichik qolsin.

`minSdk = 26` (Android 8.0) - Android 16 maqsad qilingan, lekin eski
qurilmalarda ham o'rnatilishi uchun 36 qilib qo'yilmagan.

---

## 3. Qurish (Windows PowerShell)

```powershell
cd launcher_app
$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-17.0.20.101-hotspot"

# Ovoz profilini mavjud audio fayldan qayta hisoblash (WAV, 16 kHz mono):
.\gradlew.bat :app:testDebugUnitTest --tests "*WakeProfileFromWavTest*" `
  "-Pyuna.wav=$env:TEMP\yuna_16k.wav" "-Pyuna.out=$env:TEMP\wake_yuna.bin"
# Hisobot: $env:TEMP\wake_yuna.bin.report.txt (bo'laklar, SNR, bo'saga, REJECT)

.\gradlew.bat :app:assembleDebug           # debug APK
.\gradlew.bat :app:assembleRelease         # release APK (keystore bo'lmasa debug imzo)
.\gradlew.bat :app:testDebugUnitTest       # JVM unit testlar (88 ta)
.\gradlew.bat :app:assembleDebugAndroidTest # instrumented APK (qurilma uchun)
.\gradlew.bat :app:lintDebug                # statik tekshiruv
```

Bitta buyruq bilan hammasi:

```powershell
.\gradlew.bat clean :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease --console=plain
```

> Internet so'rovi kerak: birinchi marta `androidx.compose.ui:ui-test-manifest`
> kabi ochiqlik paketlari yuklanadi (`--offline` rejimda birinchi urinishda
> resolved bo'lmadi).

---

## 4. Telefonga o'rnatish va "Home" qilib tanlash

```powershell
adb install -r launcher_app\app\build\outputs\apk\debug\app-debug.apk
```

1. Ilovani oching (App drawer'dan yoki `adb shell monkey -p com.yuna.launcher.debug 1`).
2. Onboarding 4 qadamdan iborat; 3-qadamda **"Standart Home qilish"** tugmasi
   `RoleManager.createRequestRoleIntent(ROLE_HOME)` so'rovini ochadi
   (Android 10+). Ro'yxatdan **Yuna Launcher** tanlanadi.
3. Role dialog mavjud bo'lmagan/istisno qilingan qurilmalarda zaxira yo'l -
   `Settings.ACTION_HOME_SETTINGS` (Sozlamalar > Ilovalar > Standart ilovalar).
4. Sozlamalar > **About** bo'limida joriy holat ko'rsatiladi
   ("Yuna hozir standart Home" yoki tugma orqali qayta so'rash).
5. Home tugmasi/gestures bilan qaytish - tizim o'zi bajaradi (manifest'da
   `HOME + DEFAULT` filtri `priority=1` bilan e'lon qilingan).

Tayyor **ovoz profilini** telefonni qayta-qayta yozmasdan yuklash (debug
ing xususiy papkasiga `run-as` orqali):

```powershell
adb push $env:TEMP\wake_yuna.bin $env:TEMP\wake_yuna.bin
adb shell run-as com.yuna.launcher.debug `
  cp /data/local/tmp/wake_yuna.bin /data/data/com.yuna.launcher.debug/files/wake_yuna.bin
```

Bundan keyin Sozlamalar > Ovoz bo'limida profil xati "5 namuna, bo'saga 70%"
ko'rinishi, "Uyg'otish so'zi"ni yoqib "Yuna" deb aytish esa yetarli.
(Eski `wake_yuna.bin` nusxasi qolgan bo'lsa - uni 7-tugma bilan o'chiring.)

---

## 5. Release imzosini o'zingiz qo'yish (hech qanday kalit repozitoriyda yo'q)

```powershell
keytool -genkeypair -v -keystore yuna-release.keystore -alias yuna `
  -keyalg RSA -keysize 2048 -validity 10000
```

So'ng kalitlarni **failga yozmasdan**, muhit o'zgaruvchilari yoki
`~/.gradle/gradle.properties` orqali bering:

```powershell
$env:YUNA_KEYSTORE_FILE     = "C:\secure\yuna-release.keystore"
$env:YUNA_KEYSTORE_PASSWORD = "..."
$env:YUNA_KEYSTORE_ALIAS    = "yuna"
$env:YUNA_KEYSTORE_KEY_PASSWORD = "..."
.\gradlew.bat :app:assembleRelease
```

`app/build.gradle.kts` shu to'rt kalitni o'qiydi; berilmagan bo'lsa debug
imzoga qaytadi (build sinmasligi uchun). R8/minify hozircha **o'chirilgan**
(`isMinifyEnabled = false`) - maqsad avval Android 16'da ishlashini tasdiqlash.

---

## 6. AI provayderini sozlash (kalit APK ichida EMAS)

Sozlamalar > **AI Provider**:

* **Base URL** - OpenUI/Soder semantikasi: `<base>/chat/completions`
  post qilinadi (masalan `https://api.groq.com/openai/v1`).
* **Model** - provayderning amaldagi modeli (telefonida tasdiqlangan:
  Groq `openai/gpt-oss-20b`). Ilova hech qanday endpoint/modelni o'ylab
  topmaydi - xato bo'lsa aniq xabar ko'rsatiladi.
* **API kalit** - `EncryptedSharedPreferences` (`SecretStore`) da saqlanadi.
  * Kod/resurs/BuildConfig/manifest/APK ichida kalit YO'Q;
  * loglar va xato xabarlariga kalit chiqarilmaydi (test bilan tekshirilgan);
  * UI'da faqat "kalit saqlangan" boolean holati ko'rinadi;
  * "Kalitni saqla (o'chirish)" bo'sh qatorda kalitni o'chiradi;
  * Maxfiylik > "Ma'lumotlarni tozalash" kalitni ham o'chiradi.
* **Sinov** tugmasi so'rovni haqiqatan yuborib, birinchi 80 belgini ko'rsatadi
  (telefonda Groq bilan "Bog'landi: OK" va suhbat javobi tasdiqlangan).
* **Dev seed (`.env` kalitini APK'siz yetkazish)** - `data/repository/DevKeySeed.kt`
  va `scripts/seed_dev_key.ps1`. Kalit Gradle/BuildConfig orqali APK'ga KO'MILMAYDI:

  ```powershell
  powershell -ExecutionPolicy Bypass -File launcher_app\scripts\seed_dev_key.ps1
  ```

  Skript `.env`'dagi faol provayder kalitini (`GROQ_API_KEY` va h.k.),
  `config.yaml` modelini va `providers/*_provider.py` BASE_URL'ini o'qib,
  `adb run-as` orqali ilovaning XUSUSIY katalogiga (`files/dev_ai_seed.txt`,
  600 ruxsat bilan) tashlaydi. Ilova ishga tushganda (`AppGraph.onStart` ->
  `DevKeySeed.importIfPresent`) fayl bir marta o'qiladi, kalit
  `EncryptedSharedPreferences`ga saqlanadi, keyin ochiq matnli fayl
  O'CHIRILADI. Bu faqat debug build'da ishlaydi (`FLAG_DEBUGGABLE` tekshiriladi;
  release'da fayl o'qilmay, yo'q qilinadi). Kalit ekranga/logga chiqarilmaydi -
  skript ham faqat uzunligini yozadi.
* Xavfsizlik: tashqi manzil faqat `https://`; `http://` faqat loopback va
  RFC1918/link-local/ULA (Ollama, LM Studio kabi mahalliy serverlar) uchun.
* Backend orqali ishlash arxitekturasi ham shu sozlash bilan yoqiladi:
  base URL'ga o'z proxy'ingizni yozing - kalit yuborilmaydi qolishi sizning
  proxy siyosatingiz (demo variantda kalit to'g'ridan-to'g'ri provayderga
  ketadi; bu cheklov quyida ro'yxatda).
* **Ko'rinish:** Sozlamalar ekrani endi OPAC binofsha gradient fon bilan
  qoplanadi (`Theme.kt` -> `Modifier.settingsBackground()`, 0xFF4A2590 ->
  0xFF2A1259) - devor qilib tanlangan rasm ustida matn o'qilmas edi. Shu
  bilan statusBars/navigationBars/imePadding inset'lari qo'llandi, ekranlar
  to'liq ko'rinadi.

## 7. Oflayn rejim (soxta javob YO'Q)

Internet bo'lmasa yoki AI xato qaytarsa `OfflineAssistant` qoidalari ishlaydi:
salomlashish, yordam, soat/sana, ochish buyruqlari, sevimlilar. Javob
"Oflayn qoida" deb belgilanadi. Buni bilmasa Yuna **"Internet yo'q, javob
uydura olmayman"** deydi - matn generatsiya qilinmaydi.

## 8. Ovoz

* `SpeechRecognizer` (bir martalik tinglash, `uz-UZ`), `TextToSpeech` (uz tili
  qurilmada bor-yo'qligi tekshiriladi; yo'q bo'lsa UI'da ✗ holati ko'rinadi).
* **Ovozli javob zanjiri (asosiy yo'l - Edge TTS):** Android'da o'zbek TTS yo'q
  (Google TTS `uz` = LANG_NOT_SUPPORTED), shuning uchun javoblar Microsoft Edge
  TTS'ida `uz-UZ-MadinaNeural` ovozi bilan sintez qilinadi:
  * `voice/edge/EdgeSecMsGec.kt` - `Sec-MS-GEC` v2 tokeni **toza Kotlin port**
    (edge-tts 7.3.1 `drm.py` moddasi; maxsus SHA-256 + CS64). To'g'riligi
    Python'dan olingan **oltin vektorlar** bilan tasdiqlangan.
  * `voice/edge/MiniWebSocket.kt` - RFC 6455 minimal WebSocket mijoji
    (SSLSocket, masked frame, ping/pong, continuation) - tashqi kutubxona yo'q.
  * `voice/edge/EdgeTts.kt` - speech.config + SSML yuborish, binary frame'lardan
    mp3 yig'ish (`audio-24khz-48kbitrate-mono-mp3`), `ConnectionId`, trace
    headers, JS-formatdagi `X-Timestamp`.
  * `VoiceManager.speak()`: internet bor bo'lsa Edge TTS -> `MediaPlayer`
    (cache'dagi mp3, ijro tugachaki o'chiriladi); sintez/ijro xatosi yoki
    internet yo'q bo'lsa Android TTS'ga qaytadi. Tezlik/ohang slayderlari
    prosody'ga (`+0%`/`+0Hz`) ko'chiriladi.
  * `assistant_settings.edge_tts_enabled` (Room v1 -> v2 migratsiyasi:
    `MIGRATION_1_2`, default YOQILGAN - `fallbackToDestructiveMigration` ISHDATILMAYDI).
  * Xatolik eslatmasi: `MediaPlayer` callback'lari main thread'da bo'lishi shart
    va `playMp3` ichidagi release INLINE bo'lishi kerak - post-qilingan release
    yangi player'ni prepare holatida o'ldirib, ijro sessiz qolardi (tuzatildi).
* Mikrofon faqat foydalanuvchi bosganda va **ruxsat berilganda** ochiladi;
  doimiy fon tinglashi yo'q. Ruxsat so'ralmagan bo'lsa UI effekti
  (`RequestMicPermission`) orqali `ActivityResultContracts.RequestPermission`
  chaqiriladi.
* Tezlik/pitch sozlanadi; ovoqli javob yoqish/o'chirish va Edge TTS toggle
  (Sozlamalar > Ovoz) mumkin.

---

## 8.1 Qahramon vizuali (laptopdagi kampanion)

* Bosh ekrandagi qahramon endi Canvas'da chizilgan binafsha Yuna EMAS -
  laptopdagi kampanion (`companion_desktop/companion.py` `paint_companion`
  protsedural kiber-render) bilan bir xil ko'rinishda.
* Kadrlar `generate_companion_assets.py` orqali o'sha renderdan PNG sifatida
  generatsiya qilinadi: 7 holat x 4 kadr, 512x512, **to'liq shaffof fonli**
  (`app/src/main/assets/characters/<holat>_NN.png`). Qayta generatsiya:
  `python launcher_app/generate_companion_assets.py` (PySide6 kerak).
* Rasm kadrlar mavjud bo'lgani uchun `YunaCharacterView` Canvas o'rinbosarini
  (binafsha soch/aura) umuman chizmaydi - qahramon orqasi shaffof, tizim
  devori ko'rinadi. Binafsha opaq fon FAQAT Sozlamalar ekranida
  (`settingsBackground()`) qoldi.
* Silliq harakat (90+ fps): PNG kadrlar STATIK poza - tana nafas oshi,
  tebranishi va hajm saqlangan siqilishi (`graphicsLayer` transformatsiyasi,
  `motionClock` har vsync'da) Compose tomonidan bajariladi; holat
  (idle/happy/speaking...) bo'yicha tezlik/ammplituda farq qiladi.
  Telefonda o'lchandi: ~122 kadr/s, 0 janky frame (gfxinfo).
* Bosh ekrandagi o'lcham kichraytirildi: 300dp -> 220dp, markazga
  tekislangan (`fillMaxWidth` + `Alignment.Center`).

---

## 8.2 Qahramon joylashuvi va mahalliy eslatmalar

* **Joylashuv** (Sozlamalar > Qahramon > "Bosh ekrandagi joylashuv"):
  `characterPosition` = "top"/"center"/"bottom" - qahramon soat bilan panel
  orasidagi maydonning yuqori/markaz/past qismida turadi. Room v3
  (`assistant_settings.character_position`, default 'center').
* **Eslatmalar** (Sozlamalar > Eslatmalar tab'i) - BUTUNLAY LOKAL:
  - `reminders` jadvali (Room v3) + `ReminderScheduler` (`platform/Reminders.kt`)
    har eslatma uchun `AlarmManager.setAlarmClock` - Doze/tejamkor rejimda ham
    o'z vaqtida; internet, server, Telegram shart emas;
  - `ReminderReceiver` vaqt kelganda bildirishnoma ko'rsatadi (yuqori
    ahamiyatli "yuna_reminders" kanali), kunlik takrorlovchini avtomatik
    keyingi kunga suradi (DB'dagi `time_at` ham yangilanadi);
  - `BootReceiver` (BOOT_COMPLETED / MY_PACKAGE_REPLACED) reboot'dan keyin
    barcha alarmlarni qayta tiklaydi; o'tib ketgan bir martalik eslatma kech
    bo'lsa ham ko'rsatiladi; `AppGraph.onStart` ham qayta jadvalaydi;
  - Android 13+ `POST_NOTIFICATIONS` ruxsati so'raladi (bo'lim ichida tugma);
    ANDROID 16 DA QADAM XATO ANIQLANDI: `setAlarmClock` ham
    `SCHEDULE_EXACT_ALARM` ruxsatini talab qiladi (bo'lmasa SecurityException).
    Tuzatildi: manifestga ruxsat qo'shildi, ruxsat bo'lmasa avtomatik
    `setAndAllowWhileIdle` (noexact, ~15 daqiqagacha kechikishi mumkin)ga
    tushadi, bo'limda "Aniq alarm ruxsati" status qatori + tizim sozlamasiga
    olib boruvchi tugma bor;
  - UI: matn + sana (M3 DatePicker) + soat (M3 TimePicker) + "har kuni"
    toggle + ro'yxat/o'chirish. `Reminder.nextRepeatAfter` sof mantiqiy funksiya
    - JVM testlarda qoplangan.

## 8.3 Ovozli / matnli eslatma (o'zbekcha NLU)

Foydalanuvchi qahramonga ovoz yoki suhbat matni bilan "sana + vaqt + nima
eslatish"ni aytadi - Yuna uni tushunib, xuddi yuqoridagi lokal eslatma
kabi yaratadi (ovoz STT matnga aylanadi, keyin bitta yo'l: chat = mikrofon).

* `assistant/ReminderParser.kt` - SOF Kotlin (Androidga bog'liq emas, `now`
  tashqaridan beriladi), gapdan vaqt + matn + kunlik takrorlanishni ajratadi:
  - trigger: "eslat", "eslatma", "yodga ol", "esginga sol", "xabar ber",
    "unutma" va h.k. - trigger bo'lmasa yoki vaqt tanilmasa `null` qaytaradi
    (soxta vaqt/qo'ymaydi - so'rov AI yoki boshqa yo'lga o'tadi);
  - vaqt: "20 daqiqadan keyin", "2 soatdan so'ng", "soat 18:30 da",
    "soat 1847 da" (ajratgichsiz HHMM), "ertaga soat 7 da", "payshanba kuni",
    "26 oktabr", "bugun kechqurun soat 6 da" (PM siljishi), "har kuni ...";
  - son so'zlari raqamga aylanadi ("o'n besh" -> 15), vaqt ifodasi + yordamchi
    so'zlar matndan chiqariladi ("soat 20 daqiqadan keyin suv ichishni eslat"
    -> matn "suv ichishni").
* `CommandRouter.route()` 0-qadamda parserni chaqiradi (boshqa buyruqlardan
  avval, chunki eslatma gaplarida "soat", "och", "qo'y" ham uchraydi) va
  `Command.SetReminder` qaytaradi; `DefaultAssistantEngine` uni `AppGateway
  .addReminder` orqali Room + AlarmManager'ga yozadi va "Eslatma qo'yildi: ..."
  deb javob beradi.
* JONLI TASDIQLANDI (Infinix, Android 16): suhbatga "3 daqiqadan keyin telefonni
  olishni eslat" yozib yuborildi -> "Eslatma qo'yildi: telefonni olishni -
  26 okt, 18:53", `dumpsys alarm`da aniq RTC_WAKEUP (showIntent = setAlarmClock
  yo'li), 18:53 da bildirishnoma otildi: "Yuna eslatmasi / telefonni olishni".

---

## 8.4 Ovoz profili: "faqat mening ovozim" + maxfiylik + xavfsizlik

To'liq ovoz quvuri (buyruq ketma-ketligi bo'yicha):
**mikrofon -> shovqinni kamaytirish -> VAD (boshlanish/tugash) -> ovoz
egasini tekshirish -> STT -> tanlangan AI provayderga yuborish -> javobni
olish -> Android TTS / Edge TTS orqali ovozli chiqarish.**

| Qadam | Kod | Izoh |
|---|---|---|
| Mikrofon | `voice/WakeWord.kt` (`WakeListener`, `WakeRecorder`) | 16 kHz mono PCM; ruxsat Android tizimidan so'raladi |
| Shovqin | `voice/AudioDsp.kt` `denoise()`/`removeDc()` | spektral gating (FFT 512, har bin 25-kvantil shovqin polisi) |
| VAD | `AudioDsp.vadSegments()` + `WakeListener` freym RMS | shovqin poliga moslashgan ikki bo'sagali |
| Ovoz tanish | `voice/Voiceprint.kt` + `voice/SpeakerMatcher.kt` | 192 o'lchamli vektor + 16x12 kadr matritsasi |
| Qaror | `voice/SpeakerGate.kt` | OWNER / UNCERTAIN / REJECT / NO_PROFILE |
| STT | `voice/VoiceManager.kt` (Android SpeechRecognizer) | 12 s timeout (Transsion dvigatel xatosidan) |
| AI | `assistant/online/*` (Atria preset + "maxsus" qo'lda rejim) | zaxira zanjiri (hozir bitta preset) |
| TTS | `voice/TtsManager.kt` + Edge TTS | `uz-UZ-MadinaNeural`, internet yo'q bo'lsa tizim TTS'iga qaytadi |

### Ovoz bo'limidagi 8 tugma (Sozlamalar > Ovoz)

`1. Ovoz profilini yaratish` (eski profil o'chiriladi - **biometrik/PIN**),
`2. Namuna yozish`, `3. Yozuv sifatini tekshirish`, `4. Shovqinni kamaytirish`
(SNR gacha/keyin), `5. Namunani saqlash (fayldan)` (.wav/.ogg/.mp3),
`6. Profilni yangilash` (qayta kalibrlash), `7. Profilni o'chirish`
(**biometrik/PIN**), `8. Mikrofonni tekshirish`.

Fayldan o'qish: `voice/WavReader` (sof Kotlin, .wav) va
`voice/AudioFileDecoder` (MediaExtractor + MediaCodec, .ogg/.mp3/.m4a ->
16 kHz mono). Eslatma: Transsion MediaStore .ogg'ni `application/ogg` deb
belgilashi mumkin, shuning uchun tanlash dialogida MIME filtri yo'q.

### Shaxsiy bo'saga (sizning faylingiz bilan o'lchangan)

`yuna meni ovozimda.ogg` -> 16 kHz WAV -> 5 ta nutq bo'lagi (740-880 ms,
SNR 27.8-31.7 dB, barchasi "yaxshi", klipping 0):

```
xom Signal        : SNR 22.0 dB, shovqin polisi 0.0024
shovqin kamaytir. : SNR 26.0 dB, shovqin polisi 0.0015   (denoise ~+4 dB)
O'zaro moslik     : 0.652 / 0.710 / 0.823 / 0.810 / 0.806
Shaxsiy bo'saga   : 70% (eng past o'z mosligi 65.2% + zaxira), gray zona 65%+
Begona (sintetik) : 47.7% => REJECT
Profil fayli      : wake_yuna.bin 7712 bayt, 5 namuna (v3 "YWK3" kodek)
```

Bo'saga `max(0.70, eng past o'z mosligi + 0.04, begona shifti + 0.03)`
(oraliq 0.70-0.90). Static 0.70 bo'lganda sizning eng zaif bo'lagingiz
(65.2%) shubhali zonaga tushadi - uyg'onadi, lekin qayta tekshiruv so'raydi.

### Ishonchsizlik va xavfli amallar

* **UNCERTAIN (gray zona)** - `wake_gray_recheck` yoqilgan bo'lsa 8 soniya
  ichida ikkinchi bo'lak kelgandagina uyg'onish (`WakeListener.pendingGrayAt`).
* **Kelishim (consensus)** - profilda 3+ namuna bo'lsa kamida 2 tasi bo'sagadan
  o'tishi shart (`SpeakerGate.CONSENSUS_*`).
* **Xavfli amal** (`SensitivePolicy`: o'chir/reset/parol/to'lov/profil
  amallari) - `auth_sensitive_required` yoqilganda biometrik yoki telefon
  PIN'i so'raladi (`voice/AuthPrompt.kt`: `BIOMETRIC_STRONG or
  DEVICE_CREDENTIAL`). Biometrik ham, PIN ham bo'lmasa amal BAJARILMAYDI.
* Ovoz orqali kelgan xavfli buyruq identifikatsiya zaif bo'lsa (REJECT /
  NO_PROFILE / UNCERTAIN) **bloklaydi**; tasdiq oynasi `ChatScreen`da
  "Ha, tasdiqlash / Yo'q, bekor qilish" bilan chiqadi va matn ko'rsatiladi.
* Tasdiqdan keyingi qurilma holati 90 soniya yashaydi (`SpeakerSession.FRESH_MS`),
  yangi ovoz hodisasi uni tozalaydi.

> **Ovoz tanish yagona xavfsizlik vositasi EMAS.** Taqlid (voice cloning) va
> oldindan yozib olingan audio (replay) hujumiga qarshi qatlam: kelishim +
> qayta tekshiruv + qurilma qulfidan o'tadigan tasdiq.

### Maxfiylik

* Mikrofon ruxsati Android tizimi oynasidan so'raladi (`RECORD_AUDIO`).
* Doimiy tinglagich ishlaganda **ko'rinarli bildirishnoma** turadi
  (`WakeService`, foregroundServiceType=`microphone`) - yashirin yozish yo'q.
* namunalar/profil (`files/wake_yuna.bin`) **faqat telefonda**, tarmoqqa
  chiqmaydi. Fayl MFCC belgilari, audio EMAS - undan ovozingizni tiklab bo'lmaydi.
* Ovoz profilini o'chirish: 7-tugma (tasdiq bilan) yoki Maxfiylik >
  "Barcha ma'lumotni tozalash" (endi `wake_yuna.bin`ni ham o'chiradi).
* Batareya: tinglagich pauza bo'lganda AudioRecord'ni **butunlay** bo'shatadi
  (`stop()`/`release()`), Transsion mikrofon qulflanib qolmasligi uchun.

### Feature versiyasi (eski namunalar buzilmasligi uchun)

`WakeProfile.featureVersion` (1 = denoise'siz, 2 = removeDc+denoise) va
`denoise` bayrog'i faylda saqlanadi; tirik tinglagich namunalarni **profil
qanday yasalgan bo'lsa shu zanjirdan** o'tkazadi. `Voiceprint.embed()`
matematikasi o'zgarmadi (eski namunalar yaroqsiz bo'lib qolmasligi uchun).

### Bu bosqichda topilib tuzatilgan haqiqiy xato

`AudioDsp.denoise()` OLA normallashtirishida signalning birinchi/oxirgi
~600 namunasi **7 barobar kuchayib** ketar edi (o'lchangan: 0.06 -> 0.44,
umumiy cho'qqi 0.40 -> 0.70; kuchli shovqinda 26.2 gacha). Sabab: chetki
freymlarda deraza yig'indi `norm` < 0.5 bo'lganda unga bo'lish. Tuzatish:
`norm` max(0.5) bilan olinadi (ichki qismda 0.5-1.0 oralig'ida to'g'ri
ishlaydi) - endi kuchayish yo'q, chetda yengil so'nish bor (`AudioDspTest
.denoiseNeverAmplifiesSignal` bilan qoplangan).

---

## 9. Testlar (12 ssenariy)

JVM unit (`app/src/test/`) - **bajarildi va yashil**:

| # | Ssenariy | Test |
|---|---|---|
| 5 | Onlayn AI muvaffaqiyatli javobi | `AssistantFlowTest.onlineSuccessAppendsHistory` |
| 6 | API xatosini boshqarish (401/429/IO) | `AssistantFlowTest.onlineFailureIsReportedNotCrash` |
| 7 | Internet yo'qligida oflayn rejim | `AssistantFlowTest.offlineWhenNoInternet` |
| 8 | Suhbat tarixi (repo/logika darajasi) | `AssistantFlowTest.chatHistoryAccumulates` |
| 9 | Sozlamalarni tiklash (logika) | `AssistantFlowTest.settingsRoundTrip` |
| 12 | Holat mashinasi (Idle/Listening) | `AssistantFlowTest.engineStateLifecycle` |
| 3,4,7,8,9,10,11,12 | qoidalar/normalizatsiya/YunaState 7 ta/JSON | `OfflineRulesTest` |
| - | Sec-MS-GEC v2 tokeni (Python edge-tts 7.3.1 oltin vektorlari) | `edge.EdgeSecMsGecTest` (2 test) |
| - | EdgeTts yordamchilari (kontrol belgilar, XML escape, chunk 4096, JS sana) | `edge.EdgeTtsHelpersTest` (5 test) |
| - | Shovqinni kamaytirish + SNR + VAD + sifat hukmi (o'zbekcha) | `AudioDspTest` (11 test; shu jumladan `denoiseNeverAmplifiesSignal`) |
| - | Ovoz qarori: gray zona, kelishim, REJECT, xavfli amallar, 90 s yangilik | `SpeakerGateTest` (12 test) |
| - | Profil fayli v3/legacy roundtrip, buzilgan fayl, shaxsiy bo'saga | `WakePrintCodecTest` (9 test) |
| - | Combined hisob (vektor+kadr) va bo'saga kalibrlash | `WakeMatcherCalibrationTest`, `VoiceprintTest` |
| - | Sizning audio faylingizni tahlil + profil chiqarish | `WakeProfileFromWavTest` (`-Pyuna.wav=...` berilsagina ishlaydi) |

Jami JVM: **88 ta test, 0 failure** (`:app:testDebugUnitTest`).

Instrumented (`app/src/androidTest/`) - **haqiqiy telefonda bajarilgan (20/20,
0 skipped, 0 failure)**:

| # | Ssenariy | Test |
|---|---|---|
| 1 | Bosh ekran ochilishi | `ui/LauncherUiTest.test01_homeScreenOpens` |
| 2 | HOME intent orqali ishga tushish | `launcher/HomeIntentTest` (4 test) |
| 3 | App Drawer ishlashi | `ui/LauncherUiTest.test03_appDrawerOpens` |
| 4 | Ilovalarni qidirish | `ui/LauncherUiTest.test04_appSearchFilters` |
| 8/9/12 | Room tarix/sozlama/qayta ochilish | `data/RoomPersistenceTest` (5 test) |
| 10 | Mikrofon ruxsati rad etilishi | `voice/VoicePermissionDeniedTest` (3 test) |
| 11 | Edge-to-edge ko'rinishi | `ui/LauncherUiTest.test11_edgeToEdgeWindow` |
| 12 | Home tugmasi -> bosh ekranga qaytish | `ui/LauncherUiTest.test12_homeIntentReturnsToHomeScreen` |

Bajarish (qurilma ulanganda):

```powershell
.\gradlew.bat :app:connectedDebugAndroidTest
# yoki: adb shell am instrument -w com.yuna.launcher.debug.test/androidx.test.runner.AndroidJUnitRunner
```

---

## 10. Kod tuzilishi

```
launcher_app/
  settings.gradle.kts, build.gradle.kts, gradle.properties, gradlew(.bat)
  app/
    build.gradle.kts            # compileSdk 36, minSdk 26, targetSdk 36
    proguard-rules.pro
    schemas/.../{1,2}.json      # Room sxema eksportlari (migratsiya referansi)
    src/main/AndroidManifest.xml
    src/main/assets/characters/            # laptop kampanion PNG kadrlari (7x4) + README.txt
    src/main/res/{values,drawable,mipmap-anydpi-v26,xml}
    src/main/java/com/yuna/launcher/
      launcher/    YunaApplication, LauncherActivity (HOME+MAIN/LAUNCHER)
      ui/          Routes, YunaViewModel, home/, apps/, chat/, settings/, onboarding/, theme/
      character/   YunaCharacterView (Canvas), CharacterAssets (frame qidiruv)
      assistant/   AssistantContracts, DefaultAssistantEngine, AssistantRouter,
                   CommandRouter, YunaMemory, online/(OnlineAI, JsonMini), offline/
      voice/       VoiceManager (STT + Edge/TTS zanjiri + VoiceStatus),
                   voice/edge/ (EdgeSecMsGec, MiniWebSocket, EdgeTts)
      data/local/  Entities, Daos, YunaDatabase (version 2, MIGRATION_1_2)
      data/repository/ Repositories, SecretStore (EncryptedSharedPreferences),
                   DevKeySeed (debug-only `.env` kalit seed importi)
      domain/model/ Models.kt      domain/repository/ Interfaces.kt
      platform/    AppsPlatform, PlatformServices
      di/          AppGraph (qo'lda DI)
    src/test/java/         TestFakes, AssistantFlowTest, OfflineRulesTest
    src/androidTest/java/  RoomPersistenceTest, LauncherUiTest, HomeIntentTest,
                           VoicePermissionDeniedTest
  scripts/seed_dev_key.ps1     # .env kalitini adb run-as bilan telefonga yetkazadi
```

---

## 11. Cheklovlar (ochiq-oydin)

1. **Mikrofon ruxsati rad etilgan holati** alohida qurilmada (ruxsat `pm revoke`
   bilan olingach) qayta sinov kerak - Infinix'da ruxsat berilgani uchun
   `VoicePermissionDeniedTest` dastlab skip bo'lgan. Onlayn AI (Groq kalit
   `.env`'dan seed orqali), Home roliga o'tkazish va Home tugmasida bosh
   ekranga qaytish endi to'liq tasdiqlangan.
2. **Retrofit/Ktor ishlatilmagan** - AI so'rovlari `HttpURLConnection` +
   qo'lda yozilgan `JsonMini` orqali. Sabab: qatlam Android'siz (JVM testlanadigan)
   bo'lishi va kutubxona bog'liqliklarini kamaytirish; kamchilik - streaming
   (SSE) qo'llab-quvvatlanmaydi, javob bir bo'lakda o'qiladi.
3. **R8/minify o'chirilgan** - release APK katta (14 MB) va nozik obfuscatsiya
   yo'q.
4. **Xarakter grafikasi - Canvas o'rinbosari.** `assets/characters/` bo'sh;
   hech qanday rasm "yaratildi" deb ko'rsatilmagan.
5. **Ikonka/mavzu moslashtirish cheklangan** - faqat fon (tizim devori/rang/
   rasm tanlash), qahramon masshtabi, animatsiyalar yoqish/o'chirish.
   Ikonka packlari va tematik mavzu do'koni yo'q.
6. **Widget'lar yo'q** - soat/sana Compose'da chizilgan (AppWidgetHost
   ishlatilmagan), shuning uchun uchinchi tomon widget'lari ko'rsatilmaydi.
7. **API kaliti demo rejimda to'g'ridan-to'g'ri provayderga ketadi** -
   backend-proxy arxitekturasi sozlash orqali qo'llab-quvvatlanadi, lekin
   tayyor backend yozilmagan.
8. `security-crypto:1.1.0-alpha06` alpha versiya (Android Keystore tegishli
   xatoliklarini qurilmada tekshirish kerak).
9. Ko'p tillar UI' yo'q - matnlar o'zbek tilida, hardcode.
10. Batareya/xotira o'lchovi qilinmagan; fon xizmatlari ishlatilmagan
    (tarmoq kuzatuvi faqat activity oldinda bo'lganda).
11. `lint { checkReleaseBuilds = false }` - Windows + OneDrive muhitida
    `lintVitalAnalyzeRelease` o'z `migrated-jars` faylini qulflab
    `FileSystemException` beradi (kod xatosi emas). Lint alohida
    `:app:lintDebug` bilan yuritiladi (hozir 0 error).
12. Tizim devorini o'qish (`WallpaperManager.drawable`) koddan olib tashlandi -
    u READ_WALLPAPER_INTERNAL/MANAGE_EXTERNAL_STORAGE kabi keraksiz keng
    ruxsat talab qiladi. Tizim devori `windowShowWallpaper="true"` orqali
    allaqachon ko'rinadi.

## 12. Keyingi versiya rejas

* Android 16 qurilmasida `connectedDebugAndroidTest` + Qo'llab-quvvatlash
  (rotation, katta ekranlar, gesture navigator) rasmiylashtirilgan sinovi.
* Retrofit yoki Ktor'ga o'tish + SSE streaming javoblar va "to'xtatish" tugmasi.
* Backend-proxy (kalit telefonda qolmaydigan) rejim va demo server.
* R8 + shrinking + Play'ga joylashtirish uchun real keystore va app bundle.
* Ikonka o'lcham/torlar, keshlangan soatlarda uyqu (sleepy) rejimi,
  AppWidgetHost orqali haqiqiy widgetlar.
* Haqiqiy Yuna sprite artseti (`idle_01.png` va h.k.) + FPS sozlamasi.
