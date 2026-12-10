"""
Barcha tool'larning OpenAI-uslubidagi schema ta'riflari va ularni haqiqiy
Python funksiyalarga bog'lovchi dispatch jadvali.
"""
from tools import (
    file_ops, terminal_ops, app_control, screenshot_ops, camera_ops,
    system_ops, window_ops, ui_control, process_ops,
    browser_ops, power_ops, web_search, music_ops,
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
                "IZOH: 'lock' = LOYIHA qulfi (kompanion qulf ekrani, parol/ovoz "
                "bilan ochiladi). 'win_lock' = Windows qulfi (Win+L, tizim "
                "paroli bilan ochiladi) - faqat foydalanuvchi aniq so'rasa.\n"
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
    # ================= SICHQONCHA / KLAVIATURA (UI CONTROL) ================
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": (
                "Hozir fokusda turgan ISTALGAN dasturga matn teradi (Notepad, "
                "brauzer, Word, chat oynasi...). O'zi dastur ochmaydi, faqat "
                "joriy oynaga teradi."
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
    "analyze_screenshot": lambda a: screenshot_ops.analyze_screenshot(
        a.get("prompt", "Ushbu skrinshotda nima ko'rinyapti? Batafsil tushuntir.")
    ),
    "take_camera_photo": lambda a: camera_ops.capture_camera_frame(),
    "analyze_camera": lambda a: camera_ops.analyze_camera(
        a.get("prompt", "Kamerada hozir nima ko'rinyapti? Batafsil tushuntir.")
    ),
    # voiceprint_ops (resemblyzer/librosa) og'ir - kech (lazy) import qilinadi,
    # aks holda har bir jarayon (bot) ishga tushganda 1-2 s kutadi.
    "manage_voice_lock": lambda a: _voiceprint_ops().manage(
        a.get("action", "status"), a.get("threshold")),
    # ---- Tizim monitoring va quvvat ----
    "get_system_stats": lambda a: system_ops.get_system_stats(),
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
    # ---- Sichqoncha / klaviatura ----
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
}

FILE_SEND_TOOLS = {
    "send_file", "take_and_send_screenshot", "take_camera_photo",
    "record_screen",
}

# ESKIRTILGAN: telefonni masofadan boshqaruvchi mobile_* tool'lari (mobil
# ilova sinxron Supabase orqali ishlaydi). Telefon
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
