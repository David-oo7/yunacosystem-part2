"""
Barcha tool'larning OpenAI-uslubidagi schema ta'riflari va ularni haqiqiy
Python funksiyalarga bog'lovchi dispatch jadvali.
"""
from tools import (
    file_ops, terminal_ops, app_control, screenshot_ops, camera_ops,
    notepad_ops, obsidian_ops, system_ops, window_ops, ui_control, process_ops,
    network_ops, browser_ops, developer_ops, git_workflow,
    power_ops, face_ops, web_search, music_ops,
)
from memory import db as memory_db

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Berilgan yo'ldagi faylni o'qiydi va matnini qaytaradi.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Fayl yo'li"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Berilgan yo'lga faylni yozadi (mavjud bo'lsa ustidan yozadi).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_live_notepad",
            "description": (
                "Notepad'ni ochadi (yoki mavjudini oldinga chiqaradi) va matnni JONLI, "
                "belgi-belgi teradi - xuddi odam yoki chatda yozayotgandek, ekranda "
                "ko'rinib turadi. Bu write_file'dan farq qiladi: write_file diskka fayl "
                "sifatida yozadi, bu esa haqiqatan Notepad oynasiga real vaqtda teradi. "
                "Doston 'Notepad'da jonli yoz', 'terib ber', 'chatdagidek yoz' kabi "
                "so'zlar bilan so'raganda shu tool ishlatilsin."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Notepad'ga teriladigan matn"},
                    "new_window": {
                        "type": "boolean",
                        "description": "true bo'lsa har doim yangi Notepad oynasi ochadi, aks holda mavjudini ishlatadi",
                    },
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "Papka ichidagi fayl/papkalar ro'yxatini qaytaradi.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Berilgan papka ichida glob pattern bo'yicha fayl qidiradi (masalan '*.py').",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "pattern": {"type": "string"},
                },
                "required": ["path", "pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_file",
            "description": (
                "GLOBAL FAYL QIDIRUV (READ-ONLY): laptopdagi BARCHA mavjud disklar "
                "(C:, D:, E: ...) bo'ylab yoki berilgan bitta disk/papka ichida chuqur "
                "qidiradi. To'liq yo'l kerak emas. Foydalanuvchi 'laptopimdan top', "
                "'butun kompyuterimdan qidir', 'D diskdagi foto', 'barcha PDF fayllarni "
                "top', 'nomida X bor fayllarni top', 'ichida ... yozuvi bor faylni top' "
                "kabi so'raganda shu tool ishlatilsin. Qidiruv HECH QACHON faqat "
                "Desktop/Downloads/Documents bilan cheklanmaydi — drive berilmasa "
                "avtomatik barcha mavjud disklarni qidiradi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name_or_pattern": {
                        "type": "string",
                        "description": (
                            "Fayl nomi yoki pattern: 'report.pdf', '*.docx', 'foto' "
                            "(qisman nom). Faqat kengaytma bo'yicha qidirilsa bo'sh "
                            "qoldirish mumkin."
                        ),
                    },
                    "drive": {
                        "type": "string",
                        "description": (
                            "Disk harfi ('D', 'D:', 'disk D'), aniq papka yo'li "
                            "('D:\\Projects') yoki bo'sh/berilmagan — bu holda barcha "
                            "mavjud disklar bo'ylab qidiriladi (global qidiruv)."
                        ),
                    },
                    "extension": {
                        "type": "string",
                        "description": (
                            "Fayl kengaytmasi yoki media KATEGORIYASI bo'yicha filtr. "
                            "Aniq kengaytma: '.pdf', 'pdf', '.jpg' yoki bir nechtasi "
                            "vergul bilan: 'jpg,png,gif'. KATEGORIYA nomlari ham "
                            "qo'llab-quvvatlanadi: 'rasm' (barcha rasm/surat formatlari: "
                            "jpg, png, gif, webp va h.k.), 'video' (mp4, avi, mkv, mov "
                            "va h.k.), 'qoshiq' yoki 'musiqa' (mp3, wav, flac, m4a va "
                            "h.k. — qo'shiqlar/musiqa uchun), 'ovozli' yoki "
                            "'ovozli_xabar' (ogg, oga, opus, amr — ovozli xabarlar "
                            "uchun). Masalan 'rasmlarimni top' -> extension='rasm', "
                            "'barcha videolarni top' -> extension='video', "
                            "'qo'shiqlarimni top' -> extension='qoshiq'."
                        ),
                    },
                    "search_content": {
                        "type": "boolean",
                        "description": (
                            "true bo'lsa, matn fayllari (txt, py, js, json, csv, md, "
                            "xml, html va h.k.) ICHIDAGI matn ham qidiriladi, name_or_"
                            "pattern shu holda qidiriladigan matn bo'ladi."
                        ),
                    },
                    "modified_after": {
                        "type": "string",
                        "description": "Shu sanadan keyin o'zgartirilgan fayllar: 'YYYY-MM-DD'",
                    },
                    "modified_before": {
                        "type": "string",
                        "description": "Shu sanadan oldin o'zgartirilgan fayllar: 'YYYY-MM-DD'",
                    },
                    "min_size": {
                        "type": "integer",
                        "description": "Minimal fayl hajmi (bayt)",
                    },
                    "max_size": {
                        "type": "integer",
                        "description": "Maksimal fayl hajmi (bayt)",
                    },
                    "page": {
                        "type": "integer",
                        "description": (
                            "Natijalar juda ko'p bo'lsa sahifa raqami (1 dan boshlanadi). "
                            "Foydalanuvchi 'yana ko'rsat', 'keyingisini top' desa, "
                            "AYNAN O'SHA parametrlar bilan page'ni 1 taga oshirib qayta "
                            "chaqir."
                        ),
                    },
                    "page_size": {
                        "type": "integer",
                        "description": "Bitta sahifadagi natijalar soni (default 50)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_drives",
            "description": "Kompyuterdagi mavjud disk harflarini (C:, D:, E: ...) ko'rsatadi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_file_info",
            "description": (
                "Fayl yoki papka haqida ma'lumot beradi: hajmi, turi, oxirgi "
                "o'zgartirilgan vaqti; papka bo'lsa ichidagi fayl/papka soni va "
                "umumiy hajmi."
            ),
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_file",
            "description": (
                "Berilgan yo'ldagi faylni Telegram orqali Doston'ga jo'natadi. "
                "Faqat bitta aniq faylga ishlaydi, papkaga emas."
            ),
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_and_send_screenshot",
            "description": (
                "Ekrandan skrinshot oladi va uni tahlil qilmasdan to'g'ridan-to'g'ri "
                "rasm sifatida Doston'ga Telegram orqali yuboradi. Agar Doston skrinshotni "
                "'tahlil qil' yoki 'nima ko'rinyapti' desa, analyze_screenshot ishlatilsin."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "XAVFLI: berilgan faylni butunlay o'chiradi.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_folder",
            "description": "XAVFLI: berilgan papkani ichidagi hammasi bilan o'chiradi.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_terminal_command",
            "description": "XAVFLI: Windows terminalida (cmd) buyruq bajaradi va natijasini qaytaradi.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Dastur yoki faylni ochadi (masalan 'notepad', 'chrome', yoki fayl yo'li).",
            "parameters": {
                "type": "object",
                "properties": {"app_name_or_path": {"type": "string"}},
                "required": ["app_name_or_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "XAVFLI: ishlayotgan dastur jarayonini nomi bo'yicha yopadi (masalan 'chrome.exe').",
            "parameters": {
                "type": "object",
                "properties": {"process_name": {"type": "string"}},
                "required": ["process_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_running_apps",
            "description": "Hozir ishlayotgan barcha dasturlar ro'yxatini qaytaradi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "shutdown_system",
            "description": "XAVFLI: kompyuterni o'chiradi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "restart_system",
            "description": "XAVFLI: kompyuterni qayta yuklaydi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_camera_photo",
            "description": (
                "Laptop kamerasidan (webcam) bitta surat oladi va uni to'g'ridan-to'g'ri "
                "Doston'ga Telegram orqali yuboradi (tahlil qilmasdan)."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_camera_video",
            "description": (
                "Laptop kamerasidan (webcam) qisqa video yozib oladi va uni "
                "Telegram orqali Doston'ga yuboradi. 'kameradan video ol', "
                "'5 soniyalik video', '15 sekundlik video ol' kabi so'rovlarda "
                "ishlat. duration: 1-30 soniya (standart 5)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "duration": {
                        "type": "integer",
                        "description": "Yozish davomiyligi, soniyada (default 5, max 30)",
                    },
                    "fps": {
                        "type": "integer",
                        "description": "Kadr tezligi (default 20)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_camera",
            "description": (
                "Laptop kamerasidan kadr oladi va unda nima ko'rinayotganini tahlil qilib "
                "tushuntiradi. Doston 'kamerada nima bor', 'atrofda kim bor' kabi so'rasa ishlat."
            ),
            "parameters": {
                "type": "object",
                "properties": {"prompt": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recognize_face",
            "description": (
                "Laptop kamerasidan kadr oladi, OpenCV bilan yuzlarni ANIQLAYDI "
                "(nechta yuz borligi) va vision AI yuzlarni tavsiflaydi: taxminiy "
                "yosh, jins, ifoda va kayfiyat. Notanish kishining ismini HECH "
                "QACHON da'vo qilmaydi. Doston 'yuzni tanib ber', 'kamerada kim bor', "
                "'nechta odam bor', 'yuzlarimni sanab tavsifla' kabi so'rasa ishlat."
            ),
            "parameters": {
                "type": "object",
                "properties": {"prompt": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_voice_lock",
            "description": (
                "Ekranni ovoz bilan ochish (voiceprint) qulfini boshqaradi: "
                "holatini ko'radi, yoqadi/o'chiradi, o'xshashlik bo'sagasini "
                "(0.60-0.85) o'zgartiradi yoki ovoz namunalari o'chiradi. "
                "Doston 'ovoz qulfimni tekshir', 'ovoz bilan ochishni o'chir', "
                "'bo'sagani 0.75 qilib qo'y' desa ishlat. Ovozga YOZILISH "
                "(enroll) va mavjud ro'yxatga QO'SHIMCHA namuna (add_samples) "
                "bu tool orqali QILINMAYDI - faqat mahalliy: kampanion menyusi "
                "yoki --enroll-voice buyrug'i."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["status", "enable", "disable",
                                 "set_threshold", "remove", "enroll",
                                 "add_samples"],
                    },
                    "threshold": {
                        "type": "number",
                        "description": "set_threshold uchun 0.60-0.85 oraliq son",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_screenshot",
            "description": "Laptop ekranidan skrinshot oladi va uning mazmunini tahlil qilib tushuntiradi.",
            "parameters": {
                "type": "object",
                "properties": {"prompt": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_read_note",
            "description": (
                "Obsidian Vault ichidagi bitta Markdown note'ni o'qiydi va uning "
                "mazmuni, metadata (frontmatter) hamda wikilinklarini qaytaradi. "
                "Doston 'Python haqidagi note'ni o'q', 'bugungi daily note'ni och' "
                "kabi so'raganda ishlatiladi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Vault ichidagi nisbiy yo'l, masalan 'Programming/Python.md'",
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_create_note",
            "description": (
                "Obsidian Vault ichida yangi Markdown note yaratadi (frontmatter "
                "avtomatik qo'shiladi). Note allaqachon mavjud bo'lsa, overwrite=true "
                "berilmasa xato qaytaradi - shu orqali tasodifan ustidan yozib "
                "yuborilishining oldi olinadi. Content ichida [[Boshqa Note]] "
                "ko'rinishidagi wikilinklarni to'g'ridan-to'g'ri yozish mumkin."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Vault ichidagi nisbiy yo'l, masalan 'AI Knowledge Base/Python/Data Types.md'",
                    },
                    "title": {"type": "string", "description": "Note sarlavhasi"},
                    "content": {"type": "string", "description": "Note matni (Markdown, [[wikilink]] va tags bilan)"},
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Frontmatter uchun tag'lar ro'yxati",
                    },
                    "overwrite": {
                        "type": "boolean",
                        "description": "true bo'lsa mavjud note'ning ustidan yoziladi (default false)",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_update_note",
            "description": (
                "Obsidian Vault ichidagi mavjud note'ni yangilaydi: append (oxiriga "
                "qo'shadi), prepend (boshiga qo'shadi) yoki replace (matnni to'liq "
                "almashtiradi, frontmatter saqlanib qoladi). Doston 'bu note'ga "
                "qo'sh', 'Python note'iga bugungi ma'lumotni qo'sh' kabi so'raganda "
                "ishlatiladi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "mode": {
                        "type": "string",
                        "enum": ["append", "prepend", "replace"],
                        "description": "Default: append",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_delete_note",
            "description": "XAVFLI: Obsidian Vault ichidagi note'ni butunlay o'chiradi.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_search_notes",
            "description": (
                "Obsidian Vault ichidan fayl nomi, sarlavha, tag yoki matn mazmuni "
                "bo'yicha qidiradi. Doston 'Obsidian'dan Python haqidagi "
                "ma'lumotlarimni top', 'Obsidian'dagi AI note'larini top' kabi "
                "so'raganda ishlatiladi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Qidiriladigan so'z/ibora"},
                    "tag": {"type": "string", "description": "Faqat shu tag bilan note'larni filtrlash"},
                    "search_content": {
                        "type": "boolean",
                        "description": "true bo'lsa note matni ichida ham qidiradi (default true)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_list_notes",
            "description": "Obsidian Vault ichidagi (yoki berilgan papkadagi) Markdown fayllarni ro'yxat qiladi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "folder": {"type": "string", "description": "Vault ichidagi nisbiy papka, bo'sh bo'lsa butun Vault"},
                    "recursive": {"type": "boolean", "description": "Ichki papkalarni ham qamrab olish (default true)"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_create_daily_note",
            "description": (
                "Bugungi (yoki berilgan sanadagi) Daily Note'ni yaratadi "
                "(YYYY-MM-DD.md formatida, konfiguratsiyadagi Daily Notes papkasida). "
                "Agar allaqachon mavjud bo'lsa, uni o'qib qaytaradi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "Daily note boshlang'ich matni"},
                    "date": {"type": "string", "description": "YYYY-MM-DD, bo'lmasa bugungi sana"},
                },
                "required": [],
            },
        },
    },
    # ===================== TIZIM MONITORING VA QUVVAT =====================
    {
        "type": "function",
        "function": {
            "name": "get_system_stats",
            "description": (
                "Laptopning to'liq holati: CPU foizi, RAM, disklar, batareya, tarmoq "
                "va uptime. 'tizim holati', 'kompyuter qanday', 'CPU RAM ko'rsat', "
                "'lag ichayaptimi' kabi so'rovlarda ishlat."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sleep_system",
            "description": "XAVFLI: laptopni uyqu rejimiga o'tkazadi (sleep).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "hibernate_system",
            "description": "XAVFLI: laptopni hibernate (chuqur uyqu) rejimiga o'tkazadi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_workstation",
            "description": "XAVFLI: Windows ekranini bloklaydi (Win+L).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "logoff_system",
            "description": "XAVFLI: joriy foydalanuvchi sessiyasini yakunlaydi (logoff).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_shutdown",
            "description": (
                "Rejalashtirilgan o'chirish/qayta yuklanishni bekor qiladi. "
                "'o'chirishni bekor qil' deb so'ralsa ishlat."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "power_ops",
            "description": (
                "Quvvat va UYG'ONISH boshqaruvi - bitta tool, action tanlanadi:\n"
                "• status - quvvat/uyg'onish holati\n"
                "• wake_plan - rejalashtirilgan uyg'onish vaqti\n"
                "• wake_capabilities - bu apparatda qaysi uyg'onish yo'llari ishlaydi\n"
                "• wake_schedule - laptop uyqu/hibernate'dan belgilangan vaqtda O'ZI "
                "uyg'onib botni ishga tushiradi (time='07:30' yoki '+45m', "
                "mode='daily'|'once')\n"
                "• wake_cancel - uyg'onish rejasini o'chiradi\n"
                "• enable_wake_timers - uyg'onish soatlarini yoqadi\n"
                "• sleep, hibernate, lock, logoff, cancel_shutdown, "
                "shutdown, restart (delay daqiqa)\n"
                "Muhim: HAQIQIY O'CHIQ (S5) laptopni hech qanday tool yoqa olmaydi "
                "(WoL bu apparatda yo'q). 'O'chiq turganda yoq' so'roviga "
                "wake_capabilities javobini ko'rsating va sleep/hibernate + "
                "wake_schedule yoki enable_wake_timers taklif qiling."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": (
                            "status|wake_plan|wake_capabilities|wake_schedule|"
                            "wake_cancel|enable_wake_timers|sleep|hibernate|lock|"
                            "logoff|cancel_shutdown|shutdown|restart"
                        ),
                    },
                    "time": {
                        "type": "string",
                        "description": "wake_schedule uchun vaqt: '07:30', '+45m', '+2h'",
                    },
                    "mode": {
                        "type": "string",
                        "description": "wake_schedule: 'daily' (har kuni) yoki 'once' (bir martalik)",
                    },
                    "delay": {
                        "type": "integer",
                        "description": "shutdown/restart da necha daqiqa kutish (0 = darhol)",
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_volume",
            "description": (
                "Ovoz balandligini boshqaradi. 'ovozni 30% qil', 'ovozni balandlat', "
                "'ovozni pasaytir', 'ovozni o'chir' (mute), 'ovozni yoq' (unmute), "
                "'ovoz qancha' (get) kabi so'rovlarda ishlat."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["get", "up", "down", "set", "mute", "unmute"],
                    },
                    "level": {
                        "type": "integer",
                        "description": "0-100 foiz (faqat action='set' uchun)",
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_brightness",
            "description": "Ekran yorqinligini 0-100% oralig'ida o'rnatadi. 'yorqinlikni 50% qil' kabi.",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "integer", "description": "0-100 foiz"}},
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_brightness",
            "description": "Joriy ekran yorqinligini foizda ko'rsatadi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_control",
            "description": (
                "Media pleyerni boshqaradi (klaviaturadagi media tugmalari kabi): "
                "'qo'shiqni to'xtat/davom ettir' -> playpause, 'keyingi qo'shiq' -> "
                "next, 'oldingi qo'shiq' -> prev, 'to'xtat' -> stop."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["playpause", "next", "prev", "stop"],
                    }
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_clipboard",
            "description": "Klaviatura buferidagi (clipboard) matnni o'qib qaytaradi. 'nusxa olganimni ko'rsat' kabi.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_clipboard",
            "description": (
                "Klaviatura buferiga matn yozadi - keyin Ctrl+V bilan istalgan "
                "joyga qo'yish mumkin. 'buni nusxalab qo'y' kabi so'rovlarda ishlat."
            ),
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_notification",
            "description": "Windows bildirishnomasi (toast) ko'rsatadi - eslatma berish uchun.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Sarlavha"},
                    "message": {"type": "string", "description": "Xabar matni"},
                },
                "required": ["message"],
            },
        },
    },
    # ========================= OYNALAR BOSHQARUVI =========================
    {
        "type": "function",
        "function": {
            "name": "list_windows",
            "description": (
                "Hozir ochiq turgan barcha oynalar ro'yxati (sarlavha, holat, "
                "o'lcham). 'qanday oynalar ochiq', 'ochiq dasturlarni ko'rsat' kabi."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_window",
            "description": (
                "Sarlavhasida berilgan matn bo'lgan oynani topib, oldinga chiqaradi "
                "(fokuslaydi). 'Chrome'ga o't', 'Notepad'ni oldinga chiqar' kabi."
            ),
            "parameters": {
                "type": "object",
                "properties": {"title_part": {"type": "string", "description": "Oyna sarlavhasining bir qismi"}},
                "required": ["title_part"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "window_action",
            "description": (
                "Oynaga amal qo'llaydi: minimize (kichraytirish), maximize "
                "(kengaytirish), restore (tiklash), close (yopish). title_part - "
                "oyna sarlavhasining bir qismi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title_part": {"type": "string", "description": "Oyna sarlavhasining bir qismi"},
                    "action": {
                        "type": "string",
                        "enum": ["minimize", "maximize", "restore", "close"],
                    },
                },
                "required": ["title_part", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_resize_window",
            "description": (
                "Oynani ko'chiradi va/yoki o'lchamini o'zgartiradi (piksellarda). "
                "Masalan Chrome oynasini ikkinchi monitorga ko'chirish."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title_part": {"type": "string"},
                    "x": {"type": "integer", "description": "Chap yuqori burchak X (px)"},
                    "y": {"type": "integer", "description": "Chap yuqori burchak Y (px)"},
                    "width": {"type": "integer", "description": "Kenglik (px)"},
                    "height": {"type": "integer", "description": "Balandlik (px)"},
                },
                "required": ["title_part"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "minimize_all_windows",
            "description": "Barcha oynalarni minimizatsiya qiladi (desktop ko'rinadi).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    # ================= SICHQONCHA / KLAVIATURA (UI CONTROL) ================
    {
        "type": "function",
        "function": {
            "name": "get_screen_size",
            "description": (
                "Asosiy ekran o'lchamini piksellarda qaytaradi. Sichqoncha "
                "koordinatalarini hisoblashdan OLDIN bir marta chaqirish tavsiya "
                "etiladi."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_mouse_to",
            "description": "Sichqonchani berilgan piksel koordinataga siljitadi (bosmasdan).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": (
                "Hozir fokusda turgan ISTALGAN dasturga matn teradi (Notepad, "
                "brauzer, Word, chat oynasi...). Bu type_live_notepad'dan "
                "farqli: o'zi Notepad ochmaydi, faqat joriy oynaga teradi."
            ),
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "press_key",
            "description": (
                "Bitta maxsus tugmani bosadi: enter, backspace, delete, space, tab, "
                "esc, up/down/left/right, home, end, pageup, pagedown, win, f1-f12, "
                "printscreen va h.k."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Tugma nomi, masalan 'enter'"},
                    "times": {"type": "integer", "description": "Necha marta bosish (default 1)"},
                },
                "required": ["key"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "press_hotkey",
            "description": (
                "Tugmalar kombinatsiyasini bosadi: 'ctrl+c', 'alt+f4', 'win+d', "
                "'ctrl+shift+t', 'win+r' kabi. Bu laptopni deyarli istalgan "
                "dasturda boshqarish imkonini beradi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keys": {
                        "type": "string",
                        "description": "Kombinatsiya: 'ctrl+s' yoki vergul bilan 'ctrl,shift,esc'",
                    }
                },
                "required": ["keys"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_screen",
            "description": (
                "Ekranni MP4 video sifatida yozib oladi va Telegram'ga yuboradi. "
                "'ekranni yozib ol', '10 soniyalik video ol' kabi so'rovlarda. "
                "duration: 1-60 soniya."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "duration": {"type": "integer", "description": "Yozish davomiyligi, soniyada (default 10, max 60)"},
                    "fps": {"type": "integer", "description": "Kadr tezligi (default 10)"},
                },
                "required": [],
            },
        },
    },
    # ======================= JARAYONLAR (PROCESSES) ========================
    {
        "type": "function",
        "function": {
            "name": "get_top_processes",
            "description": (
                "Eng ko'p CPU yoki RAM iste'mol qilayotgan jarayonlar (Task Manager "
                "kabi). 'nima lag qilyapti', 'CPU ni kim yeyapti', 'xotirani ko'rsat' "
                "kabi so'rovlarda ishlat."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sort_by": {"type": "string", "enum": ["cpu", "memory", "name"]},
                    "limit": {"type": "integer", "description": "Nechta jarayon (default 15)"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_process_details",
            "description": (
                "Bir jarayon haqida batafsil ma'lumot: CPU, RAM, yo'li, ishga "
                "tushgan vaqti. PID yoki nom ('chrome', '1234') beriladi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name_or_pid": {"type": "string", "description": "Jarayon nomi yoki PID raqami"}
                },
                "required": ["name_or_pid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kill_process",
            "description": (
                "XAVFLI: jarayonni PID yoki nom bo'yicha majburan o'chiradi. "
                "Bu close_app'dan kuchliroq - muzlab qolgan dasturlar uchun."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name_or_pid": {"type": "string", "description": "Jarayon nomi yoki PID"},
                    "force": {"type": "boolean", "description": "true - darhol kill, false - unumli terminate"},
                },
                "required": ["name_or_pid"],
            },
        },
    },
    # =========================== TARMOQ / WIFI =============================
    {
        "type": "function",
        "function": {
            "name": "get_wifi_status",
            "description": "Hozirgi WiFi ulanishi: SSID, signal darajasi, tezlik.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_wifi_networks",
            "description": "Atrofdagi mavjud WiFi tarmoqlar ro'yxati (signal bo'yicha saralangan).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_wifi_profiles",
            "description": (
                "Saqlangan (avval ulanilgan) WiFi profillari nomlari. Xavfsizlik "
                "sababiga ko'ra parollar ko'rsatilmaydi."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "connect_wifi",
            "description": "XAVFLI: saqlangan profil bo'yicha WiFi'ga ulanadi (joriy tarmoq uzilishi mumkin).",
            "parameters": {
                "type": "object",
                "properties": {"profile_name": {"type": "string", "description": "WiFi profil nomi"}},
                "required": ["profile_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_network_info",
            "description": "IP manzillar va tarmoq sozlamalari (ipconfig /all).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ping_host",
            "description": "Hostga ping yuboradi - internet yoki boshqa kompyuter mavjudligini tekshiradi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "description": "Masalan 'google.com' yoki IP manzil"},
                    "count": {"type": "integer", "description": "Nechta ping (default 4)"},
                },
                "required": ["host"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_internet_speed",
            "description": "Internet tezligini o'lchaydi (yuklab olish/yuklash Mbps, ping).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    # ========================= BRAUZER / INTERNET ==========================
    {
        "type": "function",
        "function": {
            "name": "open_url",
            "description": (
                "URL'ni brauzerda ochadi. 'youtube.com'ga kir', 'bu saytni och' "
                "kabi so'rovlarda. browser parametri ixtiyoriy: chrome/edge/firefox."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Sayt manzili, masalan 'youtube.com'"},
                    "browser": {"type": "string", "description": "Aniq brauzer (ixtiyoriy): chrome, edge, firefox"},
                },
                "required": ["url"],
            },
        },
    },
    # ================== ONLAYN QIDIRUV VA MUSIQA =========================
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "ONLAYN QIDIRUV - natija MATN bo'lib qaytadi (sarlavha + havola + "
                "izch). 'internetdan qidir', 'onlayn qidirib top', 'X kim', "
                "'nechta kishi', 'oxirgi yangiliklar', 'haqiqatmi' kabi savollarda "
                "BRAUZERNI OCHMASDAN shu tool'ni ishlat: natijani o'qib, "
                "foydalanuvchiga xulosa berib bo'ladi. Tarmoq talab qilinadi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Qidiruv so'rovi"},
                    "engine": {"type": "string", "enum": ["auto", "duckduckgo", "bing"]},
                    "max_results": {"type": "integer", "description": "1-10 (standart 6)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_url",
            "description": (
                "Berilgan URL'dagi sahifa MATN'ini o'qib qaytaradi - web_search "
                "natijasidagi aniq bir manbani chuqurroq o'qish kerak bo'lsa. "
                "HTML/skriptlar tozalanadi."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "max_chars": {"type": "integer", "description": "500-20000 (standart 6000)"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "music_ops",
            "description": (
                "MUSIQA bo'limi: YouTube'dan qo'shiq QIDIRIB, LAPTOPDA ijro "
                "etadi (yt-dlp bilan audio yuklab olinadi) va LOKAL kutubxonani "
                "boshqaradi.\n"
                "• search - source='youtube' (YouTube) yoki 'local' (kutubxona) "
                "bo'yicha raqamlangan ro'yxat\n"
                "• play - ro'yxat raqami (target='2'), URL yoki 'q:so'z' bo'yicha "
                "yuklab ijro etadi\n"
                "• save - xuddi shu, lekin trek kutubxonaga saqlanadi\n"
                "• pause / stop / status - ijroni boshqarish\n"
                "• library_list - lokal qo'shiqlar ro'yxati (music/ papka)\n"
                "• library_play - kutubxonadan ijro (raqam yoki nom bo'lak)\n"
                "• library_add - berilgan fayl/papkadagi audio'larni "
                "kutubxonaga nusxalash\n"
                "• open_folder - kutubxona papkasini Explorer'da ochish\n"
                "'qo'shiq qo'yib ber', 'musiqa top', 'Sevarani YouTube'dan "
                "qo'y', 'kutubxonadagini qo'y', 'qo'shiqni to'xtat' deganda "
                "SHU tool ishlatilsin."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "search", "play", "save", "pause", "stop", "status",
                            "library_list", "library_play", "library_add", "open_folder",
                        ],
                    },
                    "query": {"type": "string", "description": "qidiruv so'zi (masalan 'Sevara Yuregimni qo'yib ket')"},
                    "target": {
                        "type": "string",
                        "description": "play/save uchun: ro'yxat raqami ('2'), URL yoki 'q:so'z'; library_add uchun fayl/papka yo'li",
                    },
                    "source": {"type": "string", "enum": ["youtube", "local"]},
                    "max_results": {"type": "integer", "description": "1-10 (standart 8)"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": "Foydalanuvchi aniq eslab qolishni so'ragan qisqa, doimiy ma'lumotni saqlaydi. API kalit, token, parol yoki karta raqamini saqlamaydi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "500 belgigacha bo'lgan qisqa xotira"},
                    "category": {"type": "string", "enum": ["preference", "project", "fact", "decision", "task", "other"]},
                    "importance": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_memories",
            "description": "Foydalanuvchining saqlangan xotiralaridan kalit so'z bo'yicha qidiradi.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "category": {"type": "string", "enum": ["preference", "project", "fact", "decision", "task", "other"]}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_memories",
            "description": "Foydalanuvchining saqlangan xotiralarini ro'yxat qiladi.",
            "parameters": {"type": "object", "properties": {"category": {"type": "string", "enum": ["preference", "project", "fact", "decision", "task", "other"]}}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_memory",
            "description": "XAVFLI: ID bo'yicha saqlangan xotirani butunlay o'chiradi.",
            "parameters": {"type": "object", "properties": {"memory_id": {"type": "integer"}}, "required": ["memory_id"]},
        },
    },
    {"type": "function", "function": {"name": "git_status", "description": "Git branch va working tree holatini ko'rsatadi.", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}}, "required": ["project_path"]}}},
    {"type": "function", "function": {"name": "git_diff", "description": "Patch preview: o'zgargan fayllar statikasi va qisqa diff (kontekst qatorlari bilan).", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}, "path": {"type": "string"}, "staged": {"type": "boolean"}, "context_lines": {"type": "integer"}, "max_chars": {"type": "integer"}}, "required": ["project_path"]}}},
    {"type": "function", "function": {"name": "git_log", "description": "Oxirgi Git commitlarni ko'rsatadi.", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["project_path"]}}},
    {"type": "function", "function": {"name": "git_ops", "description": "Git yozish va rollback amallari (bitta tool).", "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": ["init", "add", "commit", "branch_list", "branch_create", "checkout", "pull", "push", "stash", "stash_list", "stash_pop", "restore_files", "rollback_all", "revert_last_commit", "patch_save", "patch_list", "patch_apply", "show", "remote", "tag_list"]}, "project_path": {"type": "string"}, "paths": {"type": "string", "description": "bo'sh ajratilgan fayllar (add/restore_files)"}, "message": {"type": "string"}, "target": {"type": "string", "description": "branch nomi, commit ref, patch fayli yoki remote branch"}, "mode": {"type": "string", "description": "commit:all, branch_create:checkout, push:upstream, stash_pop:apply, rollback_all:hard, revert_last_commit:soft"}}, "required": ["action", "project_path"]}}},
    {"type": "function", "function": {"name": "run_project_tests", "description": "XAVFLI: loyiha testlarini lokal ishga tushiradi (auto aniqlaydi).", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}, "framework": {"type": "string", "enum": ["auto", "pytest", "unittest", "jest", "vitest", "npm", "go", "cargo", "dotnet", "maven", "gradle"]}, "target": {"type": "string", "description": "bitta fayl yoki test id"}, "keyword": {"type": "string", "description": "nom bo'yicha filtr (pytest -k, jest -t)"}}, "required": ["project_path"]}}},
    {"type": "function", "function": {"name": "search_code", "description": "Koddan kalit so'z bo'yicha qisqa parchalar (indeks orqali).", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}, "query": {"type": "string"}, "max_results": {"type": "integer"}, "mode": {"type": "string", "enum": ["snippet", "paths"]}}, "required": ["project_path", "query"]}}},
    {"type": "function", "function": {"name": "read_code_window", "description": "Faylning faqat kerakli qator oralig'ini raqamlab ko'rsatadi (butun fayl o'qilmaydi).", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}, "relative_file": {"type": "string"}, "start_line": {"type": "integer"}, "lines": {"type": "integer"}}, "required": ["project_path", "relative_file"]}}},
    {"type": "function", "function": {"name": "inspect_dependencies", "description": "Dependency manifestlari va pip moslik holatini tekshiradi.", "parameters": {"type": "object", "properties": {"project_path": {"type": "string"}}, "required": ["project_path"]}}},
    {"type": "function", "function": {"name": "inspect_sqlite_database", "description": "SQLite schema va jadvallarni, ma'lumot mazmunisiz ko'rsatadi.", "parameters": {"type": "object", "properties": {"db_path": {"type": "string"}}, "required": ["db_path"]}}},
    {"type": "function", "function": {"name": "start_dev_server", "description": "XAVFLI: nomlangan dev-serverni fon jarayonida ishga tushiradi.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "command": {"type": "string"}, "project_path": {"type": "string"}, "port": {"type": "integer", "description": "server tinglaydigan port (health-check uchun)"}}, "required": ["name", "command", "project_path"]}}},
    {"type": "function", "function": {"name": "list_dev_servers", "description": "Dev-serverlar holati: jonlilik, port ochiqmi, uptime va oxirgi xato.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_dev_server_log", "description": "Dev-server logini o'qiydi; pattern bilan faqat muhim qatorlar.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "lines": {"type": "integer"}, "pattern": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "stop_dev_server", "description": "XAVFLI: nomlangan dev-serverni to'xtatadi.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "restart_dev_server", "description": "XAVFLI: agent ochgan dev-serverni qayta ishga tushiradi.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
]


def _format_memories(memories: list[dict]) -> str:
    if not memories:
        return "Xotira topilmadi."
    return "\n".join(
        f"#{item['id']} [{item['category']}, muhimlik: {item['importance']}] {item['content']}"
        for item in memories
    )


def _save_memory(arguments: dict) -> str:
    item = memory_db.save_memory(
        arguments["_user_id"], arguments["content"], arguments.get("category", "other"), arguments.get("importance", 3)
    )
    return f"✅ Xotira saqlandi: #{item['id']} [{item['category']}] {item['content']}"


def _search_memories(arguments: dict) -> str:
    memories = memory_db.search_memories(arguments["_user_id"], arguments["query"], limit=10, category=arguments.get("category"))
    return _format_memories(memories)


def _list_memories(arguments: dict) -> str:
    return _format_memories(memory_db.list_memories(arguments["_user_id"], category=arguments.get("category")))


def _delete_memory(arguments: dict) -> str:
    if memory_db.delete_memory(arguments["_user_id"], arguments["memory_id"]):
        return f"✅ Xotira #{arguments['memory_id']} o'chirildi."
    return "Xato: xotira topilmadi yoki sizga tegishli emas."


def _voiceprint_ops():
    """tools.voiceprint_ops'ni kech (lazy) import qiladi: u resemblyzer va
    librosa'ni yuklaydi (ular og'ir), shuning uchun kerak bo'lgandagina."""
    from tools import voiceprint_ops
    return voiceprint_ops

DISPATCH = {
    "read_file": lambda a: file_ops.read_file(a["path"]),
    "write_file": lambda a: file_ops.write_file(a["path"], a["content"]),
    "type_live_notepad": lambda a: notepad_ops.type_live(
        a["text"], new_window=a.get("new_window", False)
    ),
    "list_dir": lambda a: file_ops.list_dir(a.get("path", ".")),
    "search_files": lambda a: file_ops.search_files(a["path"], a["pattern"]),
    "find_file": lambda a: file_ops.find_file(
        a.get("name_or_pattern", ""),
        a.get("drive"),
        extension=a.get("extension"),
        search_content=a.get("search_content", False),
        modified_after=a.get("modified_after"),
        modified_before=a.get("modified_before"),
        min_size=a.get("min_size"),
        max_size=a.get("max_size"),
        max_results=a.get("max_results", 100),
        page=a.get("page", 1),
        page_size=a.get("page_size", 50),
        user_id=a.get("_user_id"),
    ),
    "list_drives": lambda a: file_ops.list_drives(),
    "get_file_info": lambda a: file_ops.get_file_info(a["path"]),
    "send_file": lambda a: file_ops.prepare_send(a["path"]),
    "take_and_send_screenshot": lambda a: screenshot_ops.capture_screenshot(),
    "delete_file": lambda a: file_ops.delete_file(a["path"]),
    "delete_folder": lambda a: file_ops.delete_folder(a["path"]),
    "run_terminal_command": lambda a: terminal_ops.run_terminal_command(a["command"]),
    "open_app": lambda a: app_control.open_app(a["app_name_or_path"]),
    "close_app": lambda a: app_control.close_app(a["process_name"]),
    "list_running_apps": lambda a: app_control.list_running_apps(),
    "shutdown_system": lambda a: app_control.shutdown_system(),
    "restart_system": lambda a: app_control.restart_system(),
    "analyze_screenshot": lambda a: screenshot_ops.analyze_screenshot(
        a.get("prompt", "Ushbu skrinshotda nima ko'rinyapti? Batafsil tushuntir.")
    ),
    "take_camera_photo": lambda a: camera_ops.capture_camera_frame(),
    "take_camera_video": lambda a: camera_ops.record_camera_video(
        a.get("duration", 5), fps=a.get("fps", 20)
    ),
    "analyze_camera": lambda a: camera_ops.analyze_camera(
        a.get("prompt", "Kamerada hozir nima ko'rinyapti? Batafsil tushuntir.")
    ),
    "recognize_face": lambda a: face_ops.analyze_faces(a.get("prompt")),
    # voiceprint_ops (resemblyzer/librosa) og'ir - kech (lazy) import qilinadi,
    # aks holda har bir jarayon (bot, hub) ishga tushganda 1-2 s kutadi.
    "manage_voice_lock": lambda a: _voiceprint_ops().manage(
        a.get("action", "status"), a.get("threshold")),
    "obsidian_read_note": lambda a: obsidian_ops.read_note(a["path"]),
    "obsidian_create_note": lambda a: obsidian_ops.create_note(
        a["path"],
        content=a.get("content", ""),
        title=a.get("title"),
        frontmatter={"tags": a["tags"]} if a.get("tags") else None,
        overwrite=a.get("overwrite", False),
    ),
    "obsidian_update_note": lambda a: obsidian_ops.update_note(
        a["path"], a["content"], mode=a.get("mode", "append")
    ),
    "obsidian_delete_note": lambda a: obsidian_ops.delete_note(a["path"]),
    "obsidian_search_notes": lambda a: obsidian_ops.search_notes(
        a.get("query", ""), search_content=a.get("search_content", True), tag=a.get("tag")
    ),
    "obsidian_list_notes": lambda a: obsidian_ops.list_notes(
        a.get("folder", ""), recursive=a.get("recursive", True)
    ),
    "obsidian_create_daily_note": lambda a: obsidian_ops.create_daily_note(
        content=a.get("content", ""), date=a.get("date")
    ),
    # ---- Tizim monitoring va quvvat ----
    "get_system_stats": lambda a: system_ops.get_system_stats(),
    "sleep_system": lambda a: system_ops.sleep_system(),
    "hibernate_system": lambda a: system_ops.hibernate_system(),
    "lock_workstation": lambda a: system_ops.lock_workstation(),
    "logoff_system": lambda a: system_ops.logoff_system(),
    "cancel_shutdown": lambda a: system_ops.cancel_shutdown(),
    "power_ops": lambda a: power_ops.power_ops(
        a["action"], time=a.get("time", ""), mode=a.get("mode", "daily"),
        delay=a.get("delay", 0),
    ),
    "control_volume": lambda a: system_ops.control_volume(
        a["action"], level=a.get("level", 0)
    ),
    "set_brightness": lambda a: system_ops.set_brightness(a["level"]),
    "get_brightness": lambda a: system_ops.get_brightness(),
    "media_control": lambda a: system_ops.media_control(a["action"]),
    "read_clipboard": lambda a: system_ops.read_clipboard(),
    "write_clipboard": lambda a: system_ops.write_clipboard(a["text"]),
    "show_notification": lambda a: system_ops.show_notification(
        a.get("title", "AI Agent"), a["message"]
    ),
    # ---- Oynalar boshqaruvi ----
    "list_windows": lambda a: window_ops.list_windows(),
    "focus_window": lambda a: window_ops.focus_window(a["title_part"]),
    "window_action": lambda a: window_ops.window_action(a["title_part"], a["action"]),
    "move_resize_window": lambda a: window_ops.move_resize_window(
        a["title_part"],
        x=a.get("x"), y=a.get("y"),
        width=a.get("width"), height=a.get("height"),
    ),
    "minimize_all_windows": lambda a: window_ops.minimize_all_windows(),
    # ---- Sichqoncha / klaviatura ----
    "get_screen_size": lambda a: ui_control.get_screen_size(),
    "move_mouse_to": lambda a: ui_control.move_mouse_to(a["x"], a["y"]),
    "type_text": lambda a: ui_control.type_text(a["text"]),
    "press_key": lambda a: ui_control.press_key(a["key"], times=a.get("times", 1)),
    "press_hotkey": lambda a: ui_control.press_hotkey(a["keys"]),
    "record_screen": lambda a: ui_control.record_screen(
        a.get("duration", 10), fps=a.get("fps", 10)
    ),
    # ---- Jarayonlar ----
    "get_top_processes": lambda a: process_ops.get_top_processes(
        a.get("sort_by", "cpu"), limit=a.get("limit", 15)
    ),
    "get_process_details": lambda a: process_ops.get_process_details(a["name_or_pid"]),
    "kill_process": lambda a: process_ops.kill_process(
        a["name_or_pid"], force=a.get("force", True)
    ),
    # ---- Tarmoq / WiFi ----
    "get_wifi_status": lambda a: network_ops.get_wifi_status(),
    "list_wifi_networks": lambda a: network_ops.list_wifi_networks(),
    "list_wifi_profiles": lambda a: network_ops.list_wifi_profiles(show_passwords=False),
    "connect_wifi": lambda a: network_ops.connect_wifi(a["profile_name"]),
    "get_network_info": lambda a: network_ops.get_network_info(),
    "ping_host": lambda a: network_ops.ping_host(a["host"], count=a.get("count", 4)),
    "get_internet_speed": lambda a: network_ops.get_internet_speed(),
    # ---- Brauzer ----
    "open_url": lambda a: browser_ops.open_url(a["url"], browser=a.get("browser", "")),
    # ---- Onlayn qidiruv va musiqa ----
    "web_search": lambda a: web_search.search(
        a["query"],
        engine=a.get("engine", "auto"),
        max_results=a.get("max_results", 6),
        user_id=a.get("_user_id"),
    ),
    "read_url": lambda a: web_search.read_url(
        a["url"], max_chars=a.get("max_chars", 6000)
    ),
    "music_ops": lambda a: music_ops.music_ops(
        a["action"],
        query=a.get("query", ""),
        target=a.get("target", ""),
        source=a.get("source", "youtube"),
        max_results=a.get("max_results", 8),
        user_id=a.get("_user_id"),
    ),
    # ---- Uzoq muddatli xotira ----
    "save_memory": _save_memory,
    "search_memories": _search_memories,
    "list_memories": _list_memories,
    "delete_memory": _delete_memory,
    # ---- Dasturchi vositalari ----
    "git_status": lambda a: developer_ops.git_status(a["project_path"]),
    "git_diff": lambda a: developer_ops.git_diff(
        a["project_path"], a.get("path", ""), a.get("staged", False),
        a.get("context_lines", 2), a.get("max_chars", 2500),
    ),
    "git_log": lambda a: developer_ops.git_log(a["project_path"], a.get("limit", 10)),
    "git_ops": lambda a: git_workflow.git_ops(
        a["action"], a["project_path"], a.get("paths", ""), a.get("message", ""),
        a.get("target", ""), a.get("mode", ""),
    ),
    "run_project_tests": lambda a: developer_ops.run_project_tests(
        a["project_path"], a.get("framework", "auto"), a.get("target", ""), a.get("keyword", "")
    ),
    "search_code": lambda a: developer_ops.search_code(
        a["project_path"], a["query"], a.get("max_results", 8), a.get("mode", "snippet")
    ),
    "read_code_window": lambda a: developer_ops.read_code_window(
        a["project_path"], a["relative_file"], a.get("start_line", 1), a.get("lines", 40)
    ),
    "inspect_dependencies": lambda a: developer_ops.inspect_dependencies(a["project_path"]),
    "inspect_sqlite_database": lambda a: developer_ops.inspect_sqlite_database(a["db_path"]),
    "start_dev_server": lambda a: developer_ops.start_dev_server(
        a["name"], a["command"], a["project_path"], a.get("port", 0)
    ),
    "list_dev_servers": lambda a: developer_ops.list_dev_servers(),
    "read_dev_server_log": lambda a: developer_ops.read_dev_server_log(
        a["name"], a.get("lines", 40), a.get("pattern", "")
    ),
    "stop_dev_server": lambda a: developer_ops.stop_dev_server(a["name"]),
    "restart_dev_server": lambda a: developer_ops.restart_dev_server(a["name"]),
}

FILE_SEND_TOOLS = {
    "send_file", "take_and_send_screenshot", "take_camera_photo",
    "record_screen", "take_camera_video",
}

# ESKIRTILGAN: telefonni masofadan boshqaruvchi mobile_* tool'lari (mobil
# ilova artiq TCP hub'ga ulanmaydi - sinxron Supabase orqali). Telefon
# boshqaruvi endi faqat telefon ichida (mahalliy) ishlaydi.


def execute_tool(name: str, arguments: dict, user_id: int | None = None) -> str:
    fn = DISPATCH.get(name)
    if not fn:
        return f"Xato: noma'lum tool: {name}"
    try:
        # user_id'ni argumentlarga qo'shib beramiz (masalan find_file uchun
        # pagination keshini foydalanuvchi bo'yicha ajratish uchun kerak).
        # Boshqa tool'lar bu qo'shimcha kalitni shunchaki e'tiborsiz qoldiradi.
        call_args = {**arguments, "_user_id": user_id}
        return str(fn(call_args))
    except Exception as e:
        return f"Xato ({name}): {e}"
