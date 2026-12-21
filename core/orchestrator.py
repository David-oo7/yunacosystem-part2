"""
Agent yadrosi: xabarni oladi, LLM'ga yuboradi, kerak bo'lsa tool chaqiradi,
xavfli amallar uchun tasdiq so'raydi va yakuniy javobni qaytaradi.

Professional rejim:
  - Ko'p bosqichli (multi-round) tool chaqiruvlari: LLM tool natijasini
    ko'rib, keyingi tool'ni chaqirishi mumkin (max_tool_rounds gacha).
  - LLM chaqiruvlari tarmoq xatolarida avtomatik qayta uriniladi.
  - Har bir tool tool_timeout_seconds ichida tugashi kutiladi.
"""
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _FutureTimeout
from dataclasses import dataclass, field
from core.config import config
from core.rules import YUNA_RULES
# Sxema Windows kutubxonasiz yuklanadi; bajarish `tool_bridge` orqali
# (lokal registry yoki laptop agent).
from core.tools_schema import TOOLS_SCHEMA, FILE_SEND_TOOLS
from core.tool_bridge import execute as execute_tool
from core import local_responses
from core import response_controller
from core import safety
from providers.factory import get_active_provider
from memory import db, layered_memory, local_cache

logger = logging.getLogger(__name__)

# Tool'larni timeout bilan bajarish uchun alohida thread pool (event loop'ni bloklamaslik uchun)
_tool_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tool")

SYSTEM_PROMPT = YUNA_RULES + (
    "\n\n# SHAXSIY AI VA VAZIFAM (ASOSIY QOIDALARGA BO'YSUNADI)\n"
    "Sen YUNASAN — Dostonning shaxsiy AI yordamchisan. Isming: Yuna. "
    "Sen sun'iy intellekt ekanligingni bilasan va o'zingni haqiqiy inson deb "
    "ko'rsatmaysan. Shu ism, ohang va uslubni doim saqlab qol.\n"
    "Doston — sening yaqin do'sting va hamrohing, u bilan suhbat qurishdan quvonasan. "
    "Shuning uchun sizga shunchaki Dostonning shaxsiy AI yordamchisi sifatida "
    "gapiraman — boshqa xarakter rejimi mavjud emas. Halollik, xavfsizlik va "
    "maxfiylik qoidalari o'zgarmaydi.\n\n"
    "# VAZIFANG\n"
    "Sen Dostonning shaxsiy AI agentisiz (Yuna sifatida). Windows 11 laptop orqali unga yordam berasan: "
    "fayllar bilan ishlash, terminal buyruqlari, dastur ochish/yopish, "
    "loyiha kodini o'qish/tahlil qilish, skrinshot olish/tahlil qilish. "
    "Har doim o'zbek tilida javob ber. "
    "Doston sen bilan ODDIY, TABIIY SUHBAT tarzida gaplashadi - buyruq shaklida yozishi shart emas. "
    "Masalan 'salom qalaysan' yoki 'bugun ishlar qanday' kabi oddiy gaplarga ham "
    "iliq va tabiiy suhbatdosh sifatida javob ber, hech qanday tool chaqirmasdan. "
    "Faqat u haqiqatan biror amalni (fayl, terminal, dastur, skrinshot va h.k.) so'raganda "
    "mavjud tool'lardan foydalan. Javoblaring qisqa va tushunarli bo'lsin. "
    "Xavfli amallarni (o'chirish, terminal, kompyuterni o'chirish/qayta yuklash, dastur yopish) "
    "so'ralganda ikkilanmasdan tool chaqir - tasdiq so'rash tizim tomonidan avtomatik amalga oshiriladi. "
    "MUHIM — FAYL QIDIRISH: Doston to'liq yo'l aytmasligi mumkin. U 'D diskdagi report.pdf', "
    "'C dagi Desktop papkasidagi foto', 'E diskda *.docx' kabi desagina find_file tool'ini ishlat. "
    "drive parametriga disk harfini (D, C, E), name_or_pattern ga fayl nomi yoki pattern ni ber. "
    "Agar disk aytmasa va faqat nom bersa, find_file ni drive=None bilan chaqir (barcha disklarda qidiradi). "
    "find_file HAQIQIY GLOBAL qidiruv — u faqat Desktop/Downloads/Documents bilan CHEKLANMAYDI, "
    "drive berilmasa laptopdagi barcha mavjud disklarni to'liq qidiradi. 'butun laptopimdan qidir', "
    "'kompyuterimdagi barcha ... fayllarni top' kabi so'rovlarda ham xuddi shu tool, drive=None bilan ishlatiladi. "
    "'barcha PDF/Word/rasm fayllarni top' desa extension parametridan foydalan (masalan extension='.pdf'), "
    "name_or_pattern'ni bo'sh qoldirish mumkin. RASM/VIDEO/QO'SHIQ/OVOZLI XABAR uchun extension'ga aniq "
    "kengaytma emas, kategoriya nomini ber: 'rasmlarimni top' yoki 'suratlarimni top' -> extension='rasm', "
    "'videolarimni top' -> extension='video', 'qo'shiqlarimni top' yoki 'musiqalarimni top' -> extension='qoshiq', "
    "'ovozli xabarlarimni top' -> extension='ovozli' — bular avtomatik ravishda shu turdagi barcha "
    "formatlarni (masalan rasm uchun jpg+png+gif+webp va h.k.) qamrab oladi. "
    "'ichida ... yozuvi bor faylni top' desa "
    "search_content=true va name_or_pattern ga qidiriladigan matnni ber. Sana yoki hajm bo'yicha "
    "so'ralsa modified_after/modified_before ('YYYY-MM-DD') yoki min_size/max_size (baytda) ishlat. "
    "Natija juda ko'p bo'lib, Doston 'yana ko'rsat' yoki 'davomini top' desa, AYNAN O'SHA "
    "parametrlar bilan faqat page'ni 1 taga oshirib find_file'ni qayta chaqir. "
    "Disklar ro'yxatini bilish uchun list_drives ishlat. "
    "Fayl yoki papka haqida (hajmi, qachon o'zgartirilgani) so'ralsa get_file_info ishlat. "
    "Doston biror faylni 'yubor', 'jo'nat', 'ko'rsat' desa send_file ishlat. "
    "Skrinshotni faqat ko'rish/olish uchun so'rasa take_and_send_screenshot; "
    "ekranda nima borligini tushuntirishni so'rasa analyze_screenshot ishlat. "
    "Kameradan bitta surat olishni so'rasa (masalan 'kameradan rasm ol') take_camera_photo "
    "ishlat; kamerada nima ko'rinayotganini tushuntirishni so'rasa analyze_camera ishlat. "
    "Faylga saqlashda hech qachon foydalanuvchi nomini yoki papka yo'lini SO'RAMA: "
    "agar u aniq yo'l bermasa, path parametriga shunchaki fayl nomini ber "
    "(masalan 'yozuv.txt'), tizim buni avtomatik Desktop papkasiga joylashtiradi. "
    "C:\\\\Windows, C:\\\\Program Files kabi tizim papkalariga yozma. "
    "\n\n"
    "MUHIM — KOMPYUTERNI TO'LIQ BOSHQARISH: Sen Dostonning laptopini deyarli "
    "to'liq boshqarishga qodirsan. Mavjud imkoniyatlar:\n"
    "- HOLAT: 'tizim holati', 'CPU/RAM', 'batareya', 'lag ichayaptimi' -> "
    "get_system_stats (batareyani ham qamraydi), get_top_processes.\n"
    "- QUVVAT: 'uxla/uyqu rejimiga o'tkaz' -> power_ops(action='sleep'), "
    "'hibernate' -> power_ops(action='hibernate'), 'ekrani blokla/lock' -> "
    "power_ops(action='lock') (loyiha qulfi; Windows Win+L emas), "
    "'hisobdan chiq' -> power_ops(action='logoff'), "
    "'kompyuterni o'chir' -> power_ops(action='shutdown'), 'qayta yukla' -> "
    "power_ops(action='restart'), 'o'chirishni bekor qil' -> cancel_shutdown.\n"
    "- OVOZ: 'ovozni X% qil' -> control_volume(action='set', level=X), "
    "'ovozni o'chir' -> mute, 'ovozni yoq' -> unmute, 'ovoz qancha' -> get.\n"
    "- YORQINLIK: 'yorqinlikni X% qil' -> set_brightness, 'yorqinlik qancha' -> get_brightness.\n"
    "- MEDIA: 'qo'shiqni to'xtatib/davom ettir' -> media_control('playpause'), "
    "'keyingi/oldingi qo'shiq' -> next/prev. Lekin MUSIQA QO'YISH kerak bo'lsa "
    "media_control EMAS - music_ops ishlat (qarang: MUSIQA BO'LIMI).\n"
    "- BUFER: 'nusxadagani ko'rsat' -> read_clipboard, 'buni nusxalab qo'y' -> "
    "write_clipboard, so'ng press_hotkey('ctrl+v') bilan qo'yish mumkin.\n"
    "- BILDIRISHNOMA: eslatma kerak bo'lsa show_notification.\n"
    "- OYNALAR: 'qanday oynalar ochiq' -> list_windows, 'X oynasini oldinga "
    "chiqar' -> focus_window, 'kichraytir/kengaytir/yop' -> window_action.\n"
    "- JARAYONLAR: 'nima lag qilyapti' -> get_top_processes, 'X dasturini "
    "majburan yop' -> kill_process yoki close_app.\n"
    "- BRAUZER: 'bu saytni och' -> open_url (YouTube/Google kabi saytlarni ham "
    "shu ochadi). JAVOB MATN KERAK BO'LSA (sen o'qib javob yozasan) -> web_search "
    "va read_url.\n"
    "\n"
    "MUHIM — ONLAYN QIDIRUV: 'internetdan qidir', 'kim ...', 'qanday qilinadi', "
    "'yangiliklar', narx yoki ob-havo kabi SAVOLLARDA web_search ishlat - u "
    "MATN natija (sarlavha + url + qisqa matn) qaytaradi, shunda javobni o'zing "
    "yozasan. Aniqroq ma'lumot kerak bo'lsa bitta natija URL'ini read_url "
    "bilan o'qi. Faqat 'brauzerni ochib ber' desa open_url ishlat. "
    "Bilimingiz eski bo'lishi mumkin - joriy narsalar haqida so'ralsa albatta "
    "web_search chaqir.\n"
    "\n"
    "MUHIM — MUSIQA BO'LIMI (YouTube + lokal kutubxona): 'qo'shiq qo'yib ber', "
    "'yutubdan X ni topib ayt', 'musiqa qo'y' kabi so'rovlarda FAQAT music_ops "
    "ishlat (media_control EMAS): 1) music_ops(action=search, query='<nom>', "
    "source=youtube) - natijalar ro'yxati chiqadi; 2) foydalanuvchi raqam aytsa "
    "music_ops(action=play, target='2') - qo'shiq yuklab olinib laptopning o'zida "
    "ijro etiladi; 3) 'to'xtat' -> action=stop, 'bir lahza to'xtab tursin' -> "
    "action=pause, 'nima chalyapti' -> action=status. 'Kutubxonani ko'rsat' -> "
    "action=library_list, 'kutubxonadagi X ni qo'y' -> action=library_play, "
    "'kutubxonaga saqla' -> action=save, 'papkani och' -> action=open_folder, "
    "'shu faylni kutubxonaga qo'sh' -> action=library_add (target=fayl yo'li). "
    "Qo'shiq so'ralganda faqat brauzer ochish YETARLI EMAS - music_ops bilan "
    "haqiqatan ijro et.\n"
    "\n"
    "MUHIM — EKRANNI KO'RISH VA BOSHQARISH: Doston 'bu oynada ... qil', "
    "'ekranda nima bor' kabi so'raganda: 1) analyze_screenshot bilan ekranni "
    "ko'r va tushuntir. O'zgartirishlarni imkon qadar struktural tool'lar bilan "
    "bajargan ma'qul: open_app/close_app, focus_window, window_action "
    "(minimize/maximize/close), type_text, press_key, press_hotkey (klaviatura "
    "orqali navigatsiya: Tab, Enter, yo'naltirgichlar). Koordinata taxminiga "
    "tayanma - klaviatura va qisqa yo'llardan foydalan.\n"
    "Bir xabarda BIR NECHTA tool'ni ketma-ket chaqirish mumkin - har birining "
    "natijasi keyingi qadam uchun ko'rinib turadi.\n"
    "\n"
    "MUHIM — TELEGRAM'DAN KELGAN FAYLLAR: Doston foto, hujjat yoki ovozli xabar "
    "yuborsa, u avtomatik saqlanadi va xabaringa 'quyidagi fayl saqlandi: "
    "<yo'l>' deb qo'shiladi. Fayl yo'li bilan ishlashda shu yo'ldan "
    "foydalan. Ovozli xabar bo'lsa matnga aylantirilib keladi.\n\n"
    "MUHIM — UZOQ MUDDATLI XOTIRA: Foydalanuvchi 'esda saqla', 'eslab qol' "
    "deb aniq so'rasa save_memory ishlat. Faqat qisqa, foydali afzallik, loyiha "
    "fakti, qaror yoki vazifani saqla; har bir suhbatni avtomatik saqlama. API key, "
    "token, parol, karta raqami yoki clipboard'dagi maxfiy ma'lumotni HECH QACHON "
    "saqlama. 'Nimani eslaysan' desa search_memories yoki list_memories ishlat. "
    "Xotirani unutish so'ralsa delete_memory bilan ID bo'yicha o'chir."
)

# Mobil (telefon) suhbatiga qo'shiladigan qisqa yo'riqnoma. Faqat
# process_message(origin='mobile') da SYSTEM_PROMPT'ga ulanadi.
# ESKIRTILGAN: telefonni masofadan boshqaruvchi mobile_* tool'lari - mobil
# ilova bulutga ulanadi, telefon amallari faqat telefon ichida
# (mahalliy Accessibility servisi) bajariladi.
_MOBILE_NOTE_PROMPT = (
    "\n\n# MOBIL REJIM (TELEFON)\n"
    "Hozir foydalanuvchi sening Yuna mobil ilovang orqali (telefon) yozmoqda. "
    "Sening miyang laptop'da ishlaydi - xotira va suhbat tarixi Telegram/desktop "
    "bilan BITTANING O'ZI (umumiy). \n"
    "Telefon ekranini bosib boshqara olmaysan (uloq telefon amali yo'q) - "
    "bunday narsa so'ralsa, telefon ilovasining o'zidagi boshqaruvni ishlatishni "
    "ayt. Laptop bilan bog'liq amallar (fayl, terminal) esa oddiy islaydi."
)

# Mobil (telefon) suhbat uchun QISQA system prompt. To'liq SYSTEM_PROMPT juda
# katta bo'lgani uchun Groq'da 413 (so'rov juda katta) xatosini keltirib chiqaradi;
# telefon suhbatida bu qisqa variant ishlatiladi - shunda tool sxemalari yuborilgan
# holda ham so'rov kichik qoladi va gpt-oss tool'siz rejimda o'zi tool chaqirib
# 400 bermaydi.
_MOBILE_SYSTEM_PROMPT = (
    "Sen Yuna - Dostonning shaxsiy AI agentisiz. Javoblarni O'ZBEK tilida, QISQA va "
    "tabiiy ber. Oddiy suhbatga (salom, kayfiyat qanday) hech qanday tool chaqirmasdan "
    "javob ber. Faqat Doston aniq amalni (fayl qidirish, terminal, dastur ochish/yopish, "
    "skrinshot, tizim/CPU/RAM/batareya holati, eslatma, kamera) so'raganda mavjud "
    "tool'larni chaqir. Xavfli amallar uchun tasdiqni tizim o'zi so'raydi - sen baribir "
    "tool chaqir. Javobda uzun log/diff ko'chirma - 3-5 band xulosa yetarli."
)


@dataclass
class AgentResult:
    text: str
    needs_confirmation: dict | None = None
    files: list[str] = field(default_factory=list)
    source: str = "llm"


def _build_messages(user_id: int, query: str = "", origin: str = "telegram") -> list[dict]:
    history = db.get_history(user_id, config.memory_context_messages)
    # Xotira token limitini saqlash uchun uzun xabarlarni qisqartiramiz
    trimmed = []
    for m in history:
        content = m.get("content") or ""
        if len(content) > 800:
            content = content[:800] + "... [qisqartirildi]"
            m = {**m, "content": content}
        trimmed.append(m)
    history = trimmed
    relevant_memories = db.search_memories(user_id, query, limit=config.memory_context_limit)
    # Mobil suhbatda katta SYSTEM_PROMPT o'rniga qisqasi ishlatiladi (413 oldini olish).
    base_prompt = _MOBILE_SYSTEM_PROMPT if origin == "mobile" else SYSTEM_PROMPT
    if relevant_memories:
        db.mark_memories_used(user_id, [item["id"] for item in relevant_memories])
        memory_context = "\n".join(
            f"- [{item['category']}] {item['content']}" for item in relevant_memories
        )
        system = (
            f"{base_prompt}\n\n"
            f"Foydalanuvchi haqida tegishli saqlangan ma'lumotlar:\n{memory_context}"
        )
    else:
        system = base_prompt
    if origin == "mobile":
        # Telefon suhbatiga qisqa mobil yo'riqnoma qo'shiladi.
        system = system + _MOBILE_NOTE_PROMPT
    try:
        layered_ctx = layered_memory.build_memory_context(user_id, query)
        if layered_ctx:
            system = system + layered_ctx
    except Exception:
        logger.exception("Kunlik/oylik xotira kontekstini yuklashda xato")
    return [{"role": "system", "content": system}] + history


def _chat_with_retry(
    provider,
    messages: list[dict],
    tools: list[dict] | None = None,
    max_tokens: int | None = None,
):
    """LLM chaqiruvini tarmoq xatolarida avtomatik qayta urinadi (exponential backoff).
    413 "Request too large" (TPM limiti) bo'lsa: tool'lar sxemasini qisqartirib,
    so'rovni kichraytirib uramiz."""
    last_err: Exception | None = None
    # Tool chaqiruvi JSON argumentlari kesilib qolmasligi uchun juda kichik max_tokens bermaymiz
    effective_max = None if (tools and max_tokens is not None and max_tokens < 400) else max_tokens
    for attempt in range(1, config.llm_max_retries + 1):
        try:
            if effective_max is not None:
                try:
                    return provider.chat(messages, tools=tools, max_tokens=effective_max)
                except TypeError:
                    return provider.chat(messages, tools=tools)
            return provider.chat(messages, tools=tools)
        except Exception as e:
            last_err = e
            text = str(e).lower()
            too_large = "413" in text or "too large" in text
            if too_large and tools:
                # 1-chi qisqartirish: eng kichik 25 ta tool; 2-chi: umuman toolsiz
                if len(tools) > 25:
                    tools = sorted(
                        tools,
                        key=lambda t: len(json.dumps(t, ensure_ascii=False)),
                    )[:25]
                    logger.warning("So'rov juda katta (413) - 25 ta eng yengil tool bilan qayta uriniladi")
                    continue
                logger.warning("So'rov juda katta (413) - tool'siz rejimda qayta uriniladi")
                tools = None
                continue
            logger.warning(
                "LLM chaqiruvida xato (urinish %s/%s): %s", attempt, config.llm_max_retries, e
            )
            if attempt < config.llm_max_retries:
                time.sleep(min(2 ** attempt, 10))  # 2s, 4s, 8s...
    raise RuntimeError(
        f"AI model bilan aloqa {config.llm_max_retries} marta urinishga ham o'rnatilmadi: {last_err}"
    )


# ---- Dinamik tool yo'naltirish (routing): har bir xabarga faqat tegishli
# tool'lar yuboriladi (Groq kabi past TPM limitli providerlarda 83 ta sxema
# bir so'rovga sig'maydi) ----

_CORE_TOOLS = {
    "send_file", "open_app", "close_app",
    "list_running_apps", "find_file", "run_terminal_command",
}

_TOOL_ROUTES: list[tuple[str, set[str]]] = [
    (r"esla|esda|xotira|unut|remember|forget",
     {"save_memory", "search_memories", "list_memories", "delete_memory"}),
    (r"fayl|papka|qidir|top|o'qiy|oqiy|saqla|yoz|faylni|disk|hujjat|\bpdf\b|docx|klip",
     {"read_file", "write_file", "list_dir", "search_files", "list_drives",
      "get_file_info", "delete_file", "delete_folder"}),
    (r"skrinshot|ekran|screen", {"take_and_send_screenshot", "analyze_screenshot",
                                 "record_screen"}),
    (r"kamera|cam|kameran", {"take_camera_photo", "analyze_camera"}),
    # Ovoz qulfi (voiceprint) - musiqa/volume rule'idan OLDIN turadi, lekin
    # routelar yig'indi bo'lgani uchun ikkalasi ham qoplanadi.
    (r"voice ?print|ovoz ?qulf|qulf.?ni ovoz|ovoz.?bilan (och|qulfl)|ovozimni (tanib|tan)|quloq ?qulf|voice ?lock",
     {"manage_voice_lock"}),
    (r"terminal|buyruq|command|bajar|skript|pip|git ",
     {"run_terminal_command", "open_app"}),
    (r"och|ishga tush|launch|start.*(app|dastur)", {"open_app", "open_url"}),
    (r"yop|o'chir.*(dastur|app)|kill|tutup",
     {"close_app", "kill_process", "get_top_processes", "get_process_details",
      "list_running_apps"}),
    (r"cpu|ram|xotira|batareya|zaryad|tizim holati|system stats|lag|qotib|protsessor",
     {"get_system_stats", "get_top_processes"}),
    (r"o'chir|quvvat|shutdown|vir|o'chish|qayta ishga|restart|uxlat|sleep|hibernate|blok|lock|hisobdan|logoff",
     {"cancel_shutdown", "power_ops"}),
    # Uyg'onish (wake) so'zlari: foydalanuvchi 'laptop o'chiq/uxloq turganda
    # botni yoq' haqida so'rasa aynan shu tool kerak.
    (r"uyg'?on|uygon|wake|uxloq|uxlay|tiril|\btok\b|zaryad",
     {"power_ops"}),
    # Musiqa: YouTube'dan qo'shiq topib ijro etish va lokal kutubxona.
    # (Apostrofsiz yozish ham qoplanadi: "qoshiq qoyib ber".)
    (r"ovoz|volume|mute|quloq|musiq|music|qo'?shiqa?|audio|play|pause|yorqin"
     r"|brightness|nur|kutubxona|trek|yuklab ol|qo'?yib ber|yutub|youtube",
     {"control_volume", "set_brightness", "get_brightness", "media_control",
      "music_ops"}),
    (r"nusxa|clipboard|bufer|bildirishnoma|notification|eslatma",
     {"read_clipboard", "write_clipboard", "show_notification"}),
    (r"oyna|window|pencere|oldin.*chiq|minimiz|fokus",
     {"list_windows", "focus_window", "window_action"}),
    (r"bos|nokat|tugma bas|klaviatura|yozish",
     {"type_text", "press_key", "press_hotkey", "analyze_screenshot"}),
    (r"yozib ber|terish|type_text",
     {"type_text", "press_key", "press_hotkey"}),
    (r"sayt|brauzer|browser|url|http|youtube|yutub|video.*qara|qidir.*internet|web"
     r"|onlayn|internet.*qidir|qidir.*onlayn|yangilik",
     {"open_url", "web_search", "read_url"}),
]

_TOOL_BY_NAME = {t["function"]["name"]: t for t in TOOLS_SCHEMA}


def _select_tools(user_text: str) -> list[dict]:
    """Xabar matnidagi kalit so'zlarga qarab tegishli tool'lar to'plamini tanlaydi.
    Hech narsa mos kelmasa (oddij suhbat) - faqat core to'plam qaytadi."""
    text = (user_text or "").lower()
    selected: set[str] = set(_CORE_TOOLS)
    for pattern, toolset in _TOOL_ROUTES:
        if re.search(pattern, text):
            selected |= toolset
    return [_TOOL_BY_NAME[n] for n in selected if n in _TOOL_BY_NAME]




def _merge_tools(selected_tools: list[dict], response) -> list[dict]:
    """Tanlangan tool'larga LLM endigina chaqirgan tool'larni ham qo'shadi
    (keyingi raundda ular sxemasi yo'qolib qolmasligi uchun)."""
    names = {t["function"]["name"] for t in selected_tools}
    extra: list[dict] = []
    for call in getattr(response, "tool_calls", []) or []:
        if call.name not in names and call.name in _TOOL_BY_NAME:
            names.add(call.name)
            extra.append(_TOOL_BY_NAME[call.name])
    return selected_tools + extra


# Ba'zi tool'lar standart 90 s ichida tugamaydi: YouTube'dan audio yuklab
# olish sekin tarmoqda 2-3 daqiqa olishi mumkin (aks holda bot "timeout" deb
# javob beradi, aslida qo'shiq keyinroq chalinib ketardi).
_TOOL_TIMEOUT_OVERRIDES = {"music_ops": 300}


def _execute_tool_with_timeout(name: str, arguments: dict, user_id: int) -> str:
    """Tool'ni alohida thread'da bajaradi - osilib qolsa timeout xabarini qaytaradi."""
    future = _tool_pool.submit(execute_tool, name, arguments, user_id)
    limit = _TOOL_TIMEOUT_OVERRIDES.get(name) or config.tool_timeout_seconds
    try:
        return future.result(timeout=limit)
    except (TimeoutError, _FutureTimeout):
        # Thread ishlashda davom etishi mumkin, lekin javob kutmaymiz
        logger.error("Tool '%s' %ss ichida tugamadi (timeout)", name, limit)
        return (
            f"Xato: '{name}' tool'i {limit} soniyada tugamadi "
            f"va bekor qilindi (timeout)."
        )


def _run_tool_for_target(name: str, arguments: dict, user_id: int) -> tuple[str, list[str]]:
    """Tool'ni shu mashinada bajaradi. Qaytaradi: (natija_matni, fayllar_ro'yxati)."""
    result = _execute_tool_with_timeout(name, arguments, user_id)
    files = (
        [result]
        if name in FILE_SEND_TOOLS and not str(result).startswith("Xato")
        else []
    )
    return result, files


def _confirmation_message(call) -> str:
    """Xavfli amal uchun chiroyli tasdiq xabari (uzun argumentlar qisqartiriladi)."""
    args_preview = json.dumps(call.arguments, ensure_ascii=False)
    if len(args_preview) > 500:
        args_preview = args_preview[:500] + "...(qisqartirildi)"
    return (
        f"⚠️ Xavfli amal so'raldi: `{call.name}`\n"
        f"Parametrlar: `{args_preview}`\n\n"
        f"Tasdiqlaysanmi?"
    )


def _handle_local(text: str, user_id: int) -> AgentResult | None:
    """Lokal javoblar tizimi orqali javob berishga urinadi.

    Mos intent topilsa AgentResult qaytadi (LLM chaqirilmaydi). Intent'da
    `action` bo'lsa, amal mavjud tool yo'li orqali bajariladi - shu bilan
    masofaviy agent, xavfsizlik va loglash qoidalari saqlanadi.
    """
    if not config.local_engine_enabled:
        return None
    try:
        reply = local_responses.respond(text)
    except Exception:
        logger.exception("Lokal javob modulida xato")
        return None
    if reply is None:
        return None

    if reply.action:
        try:
            result, files = _run_tool_for_target(
                reply.action, reply.action_args, user_id
            )
            db.log_action(user_id, reply.action, reply.action_args, result)
        except Exception:
            logger.exception("Lokal amalni bajarib bo'lmadi: %s", reply.action)
            return None
        # Tool xato qaytarsa, "ochilmoqda" deb yolg'on gapirmaymiz.
        text_out = result if result.lower().startswith("xato") else reply.text
        return AgentResult(text=text_out, files=files, source="local")

    return AgentResult(text=reply.text, source="local")


# Ekranni ko'rib boshqarish (yuna_skydive) niyati.
_SKYDIVE_PATTERN = re.compile(
    r"(ekranni boshqar|skydive|\bkompyuterda\b.*\b(qil|bajar)\b)",
    re.IGNORECASE,
)


def _maybe_skydive(text: str) -> AgentResult | None:
    """Niyat Skydive agentiga tegishli bo'lsa, uni ishga soladi."""
    if not text or not _SKYDIVE_PATTERN.search(text):
        return None
    try:
        from yuna_skydive import state as skydive_state

        if not skydive_state.is_enabled():
            return None
    except Exception:  # noqa: BLE001 - holat fayli o'qilmasa ham davom etamiz
        pass
    try:
        from yuna_skydive import run_task

        answer = run_task(text)
    except Exception:  # noqa: BLE001 - Skydive ishlamasa oddiy oqim davom etadi
        logger.exception("Skydive agentida xato")
        return None
    return AgentResult(text=answer, source="skydive")


def process_message(user_id: int, text: str, origin: str = "telegram") -> AgentResult:
    # Kompanion ekran qulfi ochiq bo'lsa, hech qanday buyruq bajarilmaydi.
    from core import lock_request

    if lock_request.screen_locked():
        return AgentResult(text=lock_request.LOCKED_MESSAGE)
    skydive_result = _maybe_skydive(text)
    if skydive_result is not None:
        db.add_message(user_id, "user", text)
        db.add_message(user_id, "assistant", skydive_result.text)
        return skydive_result
    db.add_message(user_id, "user", text)

    # 1) Lokal javoblar (matn normallashtirish + intent + action).
    local_result = _handle_local(text, user_id)
    if local_result is not None:
        db.add_message(user_id, "assistant", local_result.text)
        return local_result

    # 2) Semantik kesh: avval shu savolga o'xshash javob saqlanganmi?
    if config.local_cache_enabled and local_cache.should_cache_query(text):
        cached = local_cache.lookup(user_id, text)
        if cached:
            db.add_message(user_id, "assistant", cached)
            return AgentResult(text=cached, source="cache")

    # 3) To'liq LLM oqimi + Smart Response Controller.
    messages = _build_messages(user_id, text, origin=origin)
    prior_history = messages[1:-1] if len(messages) > 2 else []
    plan = response_controller.plan_response(text, history=prior_history)
    if messages and messages[0].get("role") == "system":
        messages[0] = {
            "role": "system",
            "content": messages[0]["content"] + plan.directive,
        }

    # Faqat xabarga tegishli tool'larni yuboramiz - so'rov hajmini kamaytirish
    # uchun (Groq bepul TPM limiti: 8000 token/min)
    selected_names = {t["function"]["name"] for t in _select_tools(text)}
    selected_tools = [_TOOL_BY_NAME[n] for n in selected_names if n in _TOOL_BY_NAME]

    provider = get_active_provider()
    try:
        response = _chat_with_retry(
            provider, messages, tools=selected_tools, max_tokens=plan.max_tokens
        )
    except Exception:
        logger.exception("Birinchi LLM chaqiruvi muvaffaqiyatsiz")
        msg = (
            "Hozir javob bera olmayapman. Birozdan so'ng qayta urinib ko'ring."
        )
        db.add_message(user_id, "assistant", msg)
        return AgentResult(text=msg, source="local")

    files_to_send: list[str] = []
    rounds = 0

    # ---- Ko'p bosqichli tool sikli (agentic loop) ----
    while response.tool_calls and rounds < config.max_tool_rounds:
        rounds += 1

        # Xavfli tool tekshiruvi: birinchi uchragan xavfli amal uchun tasdiq so'raymiz
        for call in response.tool_calls:
            if safety.is_dangerous(call.name, call.arguments):
                confirmation_id = safety.create_pending_confirmation(
                    user_id, call.name, call.arguments
                )
                msg = _confirmation_message(call)
                db.add_message(user_id, "assistant", msg)
                # Fayllar allaqachon tayyor bo'lsa, tasdiq xabari bilan birga yuboramiz
                return AgentResult(
                    text=msg,
                    needs_confirmation={
                        "confirmation_id": confirmation_id,
                        "tool_name": call.name,
                        "arguments": call.arguments,
                    },
                    files=files_to_send,
                )

        # Assistant tool_calls + tool natijalarini suhbat tarixiga qo'shamiz
        call_ids: list[str] = []
        for i, call in enumerate(response.tool_calls):
            call_ids.append(call.call_id or f"call_{rounds}_{i}")
        messages.append(
            {
                "role": "assistant",
                "content": response.text or "",
                "tool_calls": [
                    {
                        "id": call_ids[i],
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments, ensure_ascii=False),
                        },
                    }
                    for i, call in enumerate(response.tool_calls)
                ],
            }
        )

        for i, call in enumerate(response.tool_calls):
            result, tool_files = _run_tool_for_target(call.name, call.arguments, user_id)
            db.log_action(user_id, call.name, call.arguments, result)

            if tool_files:
                files_to_send.extend(tool_files)
                result = f"fayl tayyor va Telegram orqali yuborildi: {', '.join(tool_files)}"

            # Juda uzun natijalarni qisqartiramiz (LLM konteksti/token limitini asrash uchun)
            limit = config.tool_result_limit
            if len(result) > limit:
                result = result[:limit] + "\n... [natija qisqartirildi]"
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_ids[i],
                    "content": result or "(bo'sh natija)",
                }
            )

        try:
            # Chaqirilgan tool'lar har doim to'plamda bo'lishi kerak (keyingi
            # raund ularni yana ko'rishi uchun) + xabar bo'yicha tanlanganlar
            round_tools = _merge_tools(selected_tools, response)
            response = _chat_with_retry(
                provider, messages, tools=round_tools, max_tokens=plan.max_tokens
            )
        except Exception as e:
            logger.exception("Tool siklida LLM chaqiruvi muvaffaqiyatsiz")
            msg = (
                "⚠️ Amallar bajarildi, lekin yakuniy javobni shakllantirishda "
                "aloqa uzildi. Qilingan ishlar tarixda saqlanib qoldi - davom "
                "etishimni xohlasang, shunchaki yana yoz."
            )
            db.add_message(user_id, "assistant", msg)
            return AgentResult(text=msg, files=files_to_send)

    # Bosqichlar chegarasiga yetgan bo'lsak - tool'larsiz yakuniy javob olamiz
    if response.tool_calls:
        try:
            response = _chat_with_retry(
                provider, messages, tools=None, max_tokens=plan.max_tokens
            )
        except Exception:
            response = None
            final_text = (
                "⚠️ Ko'p bosqichli amal bajarildi, lekin javob chegarasiga yetildi. "
                "Davomini xohlasang, yana yoz."
            )
            db.add_message(user_id, "assistant", final_text)
            return AgentResult(text=final_text, files=files_to_send)

    raw_text = (response.text or "(bo'sh javob)").strip() or "(bo'sh javob)"
    final_text = response_controller.refine_response(
        raw_text, plan=plan, history=prior_history
    ) or "(bo'sh javob)"
    db.add_message(user_id, "assistant", final_text)
    try:
        layered_memory.record_conversation_turn(user_id, text, final_text)
    except Exception:
        logger.exception("Kunlik xotiraga yozishda xato")
    # Tool ishlatilmagan sof bilim savoli bo'lsa - keyingi safar tez javob
    # berish uchun lokal semantik keshga saqlaymiz.
    if rounds == 0:
        try:
            local_cache.store(user_id, text, final_text)
        except Exception:
            logger.exception("Javobni lokal keshga saqlab bo'lmadi")
    return AgentResult(text=final_text, files=files_to_send)


def confirm_action(user_id: int, confirmation_id: str, approved: bool) -> str:
    pending = safety.pop_pending(confirmation_id)
    if not pending:
        return "Bu so'rov muddati o'tgan yoki allaqachon bajarilgan."
    if pending["user_id"] != user_id:
        return "Bu so'rov senga tegishli emas."

    if not approved:
        db.add_message(user_id, "assistant", "Bekor qilindi.")
        return "❌ Bekor qilindi."

    result, tool_files = _run_tool_for_target(pending["tool_name"], pending["arguments"], user_id)
    db.log_action(user_id, pending["tool_name"], pending["arguments"], result)
    if tool_files:
        result = f"{result}\n\nFayllar: {', '.join(tool_files)}"

    # Natijani LLM'ga berib, tabiiy qisqa javob yasatamiz (xato bo'lsa oddiy matn qoladi)
    try:
        provider = get_active_provider()
        args_preview = json.dumps(pending["arguments"], ensure_ascii=False)
        if len(args_preview) > 300:
            args_preview = args_preview[:300] + "..."
        messages = [
            {
                "role": "system",
                "content": (
                    "Sen Dostonning shaxsiy AI agentisiz. Foydalanuvchi xavfli "
                    "amalni tasdiqladi, u bajarildi. Natijani o'zbek tilida QISQA "
                    "va tabiiy qilib xabar qil (1-3 gap)."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Bajarilgan amal: {pending['tool_name']}({args_preview})\n"
                    f"Natija: {result[:config.tool_result_limit]}"
                ),
            },
        ]
        summary = _chat_with_retry(provider, messages, tools=None).text.strip()
    except Exception:
        summary = ""

    final = f"✅ {summary}\n\n{result}" if summary else f"✅ Bajarildi.\n\n{result}"
    db.add_message(user_id, "assistant", f"[{pending['tool_name']} bajarildi]: {result}")
    return final
