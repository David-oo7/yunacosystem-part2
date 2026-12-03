"""
ONLAYN QIDIRUV (internet): so'rovni yuborib, natijalarni MATN ko'rinishida
qaytaradi - ya'ni bot javobni o'qiy oladi, faqat brauzer ochib bermaydi.

Brauzerda qidiruv sahifasini ochish (browser_ops.open_url) LLM'ga hech narsa
qaytarmaydi - shunda model natijani ko'rish uchun skrinshot + tahlil qilishiga
to'g'ri keladi (sekin va noaniq). Bu modul esa bir necha soniyada tayyor matn
beradi.

Bog'liqlik: FAQAT Python'ning o'zi (urllib, json, re) - requests/bs4 kerak
emas. DuckDuckGo'ning `html` endpoint'i va Bing'ning statik HTML'i ajratib
olinadi. Birinchisi ishlamasa ikkinchisiga o'tadi (engine="auto").

Eslatma: bu sahifalar reklama/cookie qatlamini qaytarishi mumkin, shuning
uchun matnni tozalash (_clean) qat'iy - xavfsizlik nuqtai nazaridan ham
faqat o'qiladigan matn qaytadi, HTML emas.
"""
from __future__ import annotations

import base64
import html as html_lib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

# Brauzerdek User-Agent: ba'zi saytlar bo'sa UA'siz so'rovni rad etadi.
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_TIMEOUT = 15
_MAX_PAGE_CHARS = 6000

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


# ------------------------------ yordamchilar --------------------------------


def _http_get(url: str, data: dict | None = None, timeout: int = _TIMEOUT) -> str:
    """Sahifani yuklab, UTF-8 matnini qaytaradi (xatoda RuntimeError)."""
    body = None
    if data:
        body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,uz;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f"ulanib bo'lmadi ({e})") from e
    return raw.decode(charset, errors="replace")


def _clean(text: str) -> str:
    """HTML teg'larini olib tashlaydi, entitilarni ochadi, ortiqcha
    bo'shliqlarni siqadi."""
    if not text:
        return ""
    # <script>/<style> bloklari butunlay olib tashlanadi
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
    text = _TAG_RE.sub(" ", text)
    text = html_lib.unescape(text)
    # nbsp va boshqa no'normal bo'shliqlar
    text = text.replace("\xa0", " ").replace("\u200b", "")
    return _SPACE_RE.sub(" ", text).strip()


def _truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _resolve_ddg_href(href: str) -> str:
    """DuckDuckGo redirect'ini ('/l/?uddg=<encoded>') haqiqiy URL'ga yozadi."""
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    if "duckduckgo.com/l/" in href:
        qs = urllib.parse.urlparse(href).query
        real = urllib.parse.parse_qs(qs).get("uddg", [""])[0]
        return real or href
    return href


# ------------------------------ qidiruv manbalari ---------------------------


def _parse_duckduckgo(page: str, max_results: int) -> list[dict]:
    """html.duckduckgo.com sahifasidan sarlavha/URL/izchni ajratadi."""
    out: list[dict] = []
    # Sarlavhalar: <a class="result__a" href="..."> ... </a>
    for m in re.finditer(
        r'<a[^>]+class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        page, re.S,
    ):
        url = _html_unescape_attr(_resolve_ddg_href(m.group(1)))
        title = _clean(m.group(2))
        if url and title:
            out.append({"title": title, "url": url, "snippet": ""})
    # Izchlar: <a class="result__snippet" ...>...</a> (tartib bo'yicha moslasadi)
    snippets = [
        _clean(m.group(1))
        for m in re.finditer(
            r'<a[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>', page, re.S
        )
    ]
    for i, item in enumerate(out):
        if i < len(snippets):
            item["snippet"] = snippets[i]
    return out[:max_results]


def _resolve_bing_href(href: str) -> str:
    """Bing'ning '/ck/a?..&u=a1<base64>' redirect'ini haqiqiy URL'ga yozadi.

    Aks holda foydalanuvchiga (va LLM'ga) bing.com havolasi ko'rinadi - uni
    ochish sahnani almashtiradi va read_url uchun ham noqulay.
    """
    if not href:
        return ""
    href = html_lib.unescape(href)
    if "/ck/a" not in href:
        return href
    query = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
    raw = (query.get("u") or [""])[0].strip()
    if not raw.startswith("a1"):
        return href
    body = raw[2:] + "=" * (-len(raw[2:]) % 4)
    try:
        real = base64.urlsafe_b64decode(body).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - base64 buzilgan bo'lsa redirect qoladi
        return href
    return real if real.startswith(("http://", "https://")) else href


def _parse_bing(page: str, max_results: int) -> list[dict]:
    """bing.com/search sahifasidagi <li class="b_algo"> bloklari."""
    out: list[dict] = []
    for block in re.findall(
        r'<li class="b_algo".*?</li>', page, re.S
    )[: max_results * 3]:
        m = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        url = _resolve_bing_href(_html_unescape_attr(m.group(1)))
        title = _clean(m.group(2))
        sn = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        out.append({
            "title": title,
            "url": url,
            "snippet": _clean(sn.group(1)) if sn else "",
        })
        if len(out) >= max_results:
            break
    return out


def _html_unescape_attr(value: str) -> str:
    return html_lib.unescape(value or "").strip()


# ------------------------------ public API ----------------------------------


def search(
    query: str,
    engine: str = "auto",
    max_results: int = 6,
    user_id: int | None = None,
) -> str:
    """Internetdan qidiradi va raqamlangan natijalar ro'yxatini qaytaradi.

    query       - qidiruv so'zi (masalan "O'zbekiston aholisi 2026")
    engine      - 'auto' (DDG, bo'lmasa Bing), 'duckduckgo' yoki 'bing'
    max_results - 1..10
    """
    query = (query or "").strip()
    if not query:
        return "Xato: qidiruv so'zi bo'sh."
    try:
        max_results = max(1, min(int(max_results or 6), 10))
    except (TypeError, ValueError):
        max_results = 6

    engine = (engine or "auto").strip().lower()
    order: list[tuple[str, Callable[[], list[dict]]]] = []
    if engine in ("duckduckgo", "ddg", "auto"):
        order.append(("DuckDuckGo", lambda: _search_duckduckgo(query, max_results)))
    if engine in ("bing", "auto"):
        order.append(("Bing", lambda: _search_bing(query, max_results)))
    if not order:
        order.append(("DuckDuckGo", lambda: _search_duckduckgo(query, max_results)))

    errors: list[str] = []
    for label, runner in order:
        try:
            results = runner()
        except RuntimeError as e:
            errors.append(f"{label}: {e}")
            continue
        except Exception as e:  # noqa: BLE001 - tarmoq/tahlil xatolari
            errors.append(f"{label}: {e}")
            continue
        if not results:
            errors.append(f"{label}: natija topilmadi")
            continue
        lines = [f"🔎 Onlayn qidiruv: «{query}» ({label}, {len(results)} ta natija)", ""]
        for i, item in enumerate(results, 1):
            lines.append(f"{i}. {item['title']}")
            lines.append(f"   {item['url']}")
            if item.get("snippet"):
                lines.append(f"   {_truncate(item['snippet'], 260)}")
            lines.append("")
        lines.append(
            "💡 Aniqroq ma'lumot kerak bo'lsa: read_url bilan shu sahifani "
            "o'qib berishim mumkin."
        )
        return "\n".join(lines).strip()

    return (
        f"⚠️ «{query}» uchun onlayn qidiruv ishlamadi. Sabablar: "
        + "; ".join(errors)
        + "\nTarmoq yoki Telegram serveri to'sib qo'ygan bo'lishi mumkin - "
          "bir ozdan keyin qayta urinib ko'ring."
    )


def search_items(query: str, max_results: int = 8) -> list[dict]:
    """Natijalarni DICT ro'yxati ko'rinishida qaytaradi (boshqa modullar uchun).

    `search()` matn qaytarsa, bu funksiya tuzilma kerak bo'lgan joylarda
    ishlatiladi (masalan music_ops YouTube havolalarini yig'adi). Barcha
    dvigatellar ishlamasa RuntimeError ko'tariladi.
    """
    errors: list[str] = []
    try:
        max_results = max(1, min(int(max_results or 8), 15))
    except (TypeError, ValueError):
        max_results = 8
    for label, runner in (("DuckDuckGo", _search_duckduckgo), ("Bing", _search_bing)):
        try:
            items = runner(query, max_results)
        except RuntimeError as e:
            errors.append(f"{label}: {e}")
            continue
        except Exception as e:  # noqa: BLE001
            errors.append(f"{label}: {e}")
            continue
        if items:
            return items
        errors.append(f"{label}: natija topilmadi")
    raise RuntimeError("; ".join(errors))


def _search_duckduckgo(query: str, max_results: int) -> list[dict]:
    page = _http_get(
        "https://html.duckduckgo.com/html/",
        data={"q": query, "kl": "wt-wt"},
    )
    return _parse_duckduckgo(page, max_results)


def _search_bing(query: str, max_results: int) -> list[dict]:
    page = _http_get(
        "https://www.bing.com/search?"
        + urllib.parse.urlencode({"q": query, "count": max(10, max_results * 2)})
    )
    return _parse_bing(page, max_results)


def read_url(url: str, max_chars: int = _MAX_PAGE_CHARS) -> str:
    """Berilgan sahifaning MATN'ini qaytaradi (qidirilgan natijani o'qish uchun).

    HTML, skript va ortiqcha bo'shliqlar tozalanadi; rasm/fayllar o'qilmaydi.
    """
    url = (url or "").strip()
    if not url:
        return "Xato: URL bo'sh."
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    if not re.match(r"^https?://[^/\s]+", url):
        return f"Xato: URL noto'g'ri: {url}"
    try:
        max_chars = max(500, min(int(max_chars or _MAX_PAGE_CHARS), 20000))
    except (TypeError, ValueError):
        max_chars = _MAX_PAGE_CHARS

    try:
        page = _http_get(url, timeout=_TIMEOUT)
    except RuntimeError as e:
        return f"Xato: sahifani o'qib bo'lmadi ({e}): {url}"

    if "application/json" in url.lower() or page.lstrip()[:1] in ("{", "["):
        try:
            data = json.loads(page)
            return f"📄 {url}\n\n{_truncate(json.dumps(data, ensure_ascii=False, indent=1), max_chars)}"
        except Exception:
            pass

    # <title> va asosiy matn
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    title = _clean(title_m.group(1)) if title_m else ""
    text = _clean(page)
    if not text:
        return f"⚠️ Sahifa o'qildi, lekin matn topilmadi: {url}"
    return (
        f"📄 {title or url}\n"
        f"URL: {url}\n\n"
        f"{_truncate(text, max_chars)}"
    )
