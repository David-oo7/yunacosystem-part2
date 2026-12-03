"""
Lokal javoblar tizimi (Local Response Engine).

Foydalanuvchi so'rovi cloud LLM'ga yuborilishidan oldin shu yerdan o'tadi:

  1. Matn normallashtiriladi (core/text_normalize.py).
  2. Intent bazasidan (resources/yuna_intents.json) aniq, ibora yoki fuzzy
     moslik qidiriladi.
  3. Intent'da `action` bo'lsa, lokal hisoblanadi (vaqt, sana, batareya,
     kalkulyator) yoki orchestrator'ga bajarish uchun qaytariladi
     (dastur ochish - mavjud tool yo'li orqali, xavfsizlik saqlanadi).
  4. Moslik topilmasa `None` qaytadi va so'rov odatdagi LLM oqimiga o'tadi.

Modul tarmoqqa chiqmaydi va LLM'siz ishlaydi, shuning uchun offline rejimda
ham asosiy buyruqlar tez javob beradi.
"""
import ast
import json
import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from core.text_normalize import normalize, similarity, to_latin

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_PATH = BASE_DIR / "resources" / "yuna_intents.json"
DEFAULT_THRESHOLD = 0.86
MAX_QUERY_CHARS = 400

_WEEKDAYS_UZ = (
    "dushanba", "seshanba", "chorshanba", "payshanba",
    "juma", "shanba", "yakshanba",
)

# Dastur nomlari -> Windows'da ochish uchun qiymat. Faqat aniq ma'lum va
# xavfsiz aliaslar kiritiladi; noma'lum nom LLM oqimiga qoldiriladi.
_APP_ALIASES = {
    "telegram": "telegram",
    "brauzer": "https://www.google.com",
    "brauzerni": "https://www.google.com",
    "browser": "https://www.google.com",
    "chrome": "chrome",
    "xrom": "chrome",
    "edge": "msedge",
    "firefox": "firefox",
    "kalkulyator": "calc",
    "kalkulator": "calc",
    "calculator": "calc",
    "calc": "calc",
    "notepad": "notepad",
    "bloknot": "notepad",
    "explorer": "explorer",
    "fayllar": "explorer",
    "provodnik": "explorer",
    "spotify": "spotify",
    "youtube": "https://www.youtube.com",
    "vscode": "code",
    "vs code": "code",
    "code": "code",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "paint": "mspaint",
    "sozlamalar": "ms-settings:",
    "settings": "ms-settings:",
    "kamera": "microsoft.windows.camera:",
    "camera": "microsoft.windows.camera:",
    "terminal": "wt",
    "cmd": "cmd",
}

_MATH_WORDS = {
    "plyus": "+",
    "qo'shish": "+",
    "qo'shuv": "+",
    "minus": "-",
    "ayirish": "-",
    "ayiruv": "-",
    "ko'paytirish": "*",
    "ko'paytiruv": "*",
    "ko'paytirma": "*",
    "karra": "*",
    "bo'lish": "/",
    "bo'linuv": "/",
    "bo'linma": "/",
}

_MATH_CUES = (
    "nechchi", "necha", "hisobla", "hisoblab", "kalkulyator",
    "ko'paytir", "bo'lin", "bo'l", "qo'sh", "ayir", "plyus",
    "minus", "karra", "teng",
)

_EXPR_RE = re.compile(
    r"(?<![\w.])(?:\d+(?:\.\d+)?\s*[+\-*/%]\s*)+\d+(?:\.\d+)?"
)

_APOSTROPHE_LIKE_RE = re.compile("[\u02bb\u02bc\u2018\u2019\u201b`\u00b4\u2032]")


@dataclass
class LocalReply:
    """Lokal tizim qaytaradigan tayyor javob yoki bajarilishi kerak bo'lgan amal."""

    text: str
    intent: str
    action: str | None = None
    action_args: dict[str, Any] = field(default_factory=dict)


def _fill(template: str, values: dict[str, Any]) -> str:
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        return template


def _format_number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


class _SafeCalculator(ast.NodeVisitor):
    """Faqat arifmetik ifodalarni hisoblaydigan xavfsiz AST evaluator."""

    _BIN_OPS = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.FloorDiv: lambda a, b: a // b,
        ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a ** b,
    }
    _UNARY_OPS = {ast.UAdd: lambda a: a, ast.USub: lambda a: -a}

    def evaluate(self, expression: str) -> float:
        tree = ast.parse(expression, mode="eval")
        return float(self.visit(tree.body))

    def visit_BinOp(self, node: ast.BinOp) -> float:  # noqa: N802 (ast API)
        op = self._BIN_OPS.get(type(node.op))
        if op is None:
            raise ValueError("Ruxsat etilmagan amal")
        left, right = self.visit(node.left), self.visit(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Juda katta daraja")
        return op(left, right)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> float:  # noqa: N802
        op = self._UNARY_OPS.get(type(node.op))
        if op is None:
            raise ValueError("Ruxsat etilmagan amal")
        return op(self.visit(node.operand))

    def visit_Constant(self, node: ast.Constant) -> float:  # noqa: N802
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        raise ValueError("Ruxsat etilmagan qiymat")

    def generic_visit(self, node):  # noqa: D401
        raise ValueError("Ruxsat etilmagan ifoda")


class LocalResponseEngine:
    """Intent bazasi va lokal amallarni boshqaradi."""

    def __init__(
        self,
        data_path: str | Path | None = None,
        threshold: float = DEFAULT_THRESHOLD,
        rng: random.Random | None = None,
    ):
        self.data_path = Path(data_path) if data_path else DEFAULT_DATA_PATH
        self.threshold = threshold
        self._rng = rng or random.Random()
        self._entries = self._load_entries()

    # ---- yuklash ----

    def _load_entries(self) -> list[dict[str, Any]]:
        if not self.data_path.exists():
            return []
        with open(self.data_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        entries: list[dict[str, Any]] = []
        for intent in data.get("intents", []):
            if not isinstance(intent, dict) or not intent.get("responses"):
                continue
            # fallback_offline faqat offline rejimda ishlatiladi - matcher
            # uni oddiy so'rovga javob sifatida qaytarmaydi.
            if intent.get("tag") == "fallback_offline":
                continue
            patterns = [
                norm for norm in (normalize(p) for p in intent.get("patterns", []))
                if norm
            ]
            regexes = []
            for raw in intent.get("regex", []):
                try:
                    regexes.append(re.compile(raw, re.IGNORECASE))
                except re.error:
                    continue
            entries.append({"intent": intent, "patterns": patterns, "regex": regexes})
        return entries

    def reload(self) -> None:
        """Bazani qayta o'qish (fayl o'zgarganda yoki testlarda)."""
        self._entries = self._load_entries()

    # ---- matching ----

    def match(self, text: str) -> tuple[dict[str, Any], re.Match | None] | None:
        norm = normalize(text)
        if not norm or len(norm) > MAX_QUERY_CHARS:
            return None

        best: tuple[float, dict[str, Any]] | None = None
        word_count = len(norm.split())
        for entry in self._entries:
            intent = entry["intent"]
            for regex in entry["regex"]:
                match = regex.fullmatch(norm)
                if match:
                    return intent, match
            threshold = float(intent.get("threshold", self.threshold))
            for pattern in entry["patterns"]:
                score = self._score(norm, pattern, word_count)
                if score >= threshold and (best is None or score > best[0]):
                    best = (score, intent)
        return (best[1], None) if best else None

    @staticmethod
    def _score(norm: str, pattern: str, word_count: int) -> float:
        if norm == pattern:
            return 1.0
        # Ko'p so'zli ibora matn ichida uchrasa - deyarli aniq moslik.
        if " " in pattern and re.search(
            rf"(?<![\w']){re.escape(pattern)}(?![\w'])", norm
        ):
            return 0.97
        # Juda qisqa so'rovlarda fuzzy moslik ishonchsiz - faqat aniq moslik.
        if len(norm.replace(" ", "")) <= 3 or len(pattern) <= 3:
            return 0.0
        # Uzun matnda tasodifiy so'z mosligi intent'ni "o'g'irlamasin".
        if word_count > 8:
            return 0.0
        return similarity(norm, pattern)

    # ---- javob ----

    def respond(self, text: str, now: datetime | None = None) -> LocalReply | None:
        """So'rovga lokal javob qaytaradi yoki None (LLM oqimiga o'tadi)."""
        calculation = self._try_calculate(text)
        if calculation is not None:
            return calculation

        matched = self.match(text)
        if not matched:
            return None
        intent, match = matched
        action = intent.get("action")
        response = self._rng.choice(intent["responses"])
        now = now or datetime.now()

        if action == "OPEN_APPLICATION":
            app = self._extract_app(match, text)
            resolved = self._resolve_app(app) if app else None
            if not resolved:
                # Noma'lum dastur - LLM/tool oqimi o'zi hal qiladi.
                return None
            target, app_name = resolved
            return LocalReply(
                text=_fill(response, {"app_name": app_name.title()}),
                intent=intent["tag"],
                action="open_app",
                action_args={"app_name_or_path": target},
            )

        if action == "GET_CURRENT_TIME":
            values = {"time": now.strftime("%H:%M")}
        elif action == "GET_CURRENT_DATE":
            values = {
                "date": now.strftime("%d.%m.%Y"),
                "weekday": _WEEKDAYS_UZ[now.weekday()],
            }
        elif action == "GET_BATTERY_LEVEL":
            battery = self._battery_level()
            if battery is None:
                return None
            values = {"battery": battery}
        else:
            values = {}

        return LocalReply(text=_fill(response, values), intent=intent["tag"])

    # ---- yordamchi amallar ----

    @staticmethod
    def _extract_app(match: re.Match | None, text: str) -> str:
        if match and "app" in match.groupdict():
            app = (match.group("app") or "").strip()
        else:
            app = normalize(text)
        return re.sub(r"\s+", " ", app).strip()

    @staticmethod
    def _resolve_app(app: str) -> tuple[str, str] | None:
        """Dastur nomini alias jadvali bo'yicha aniqlaydi.

        "yuna telegramni och" kabi gaplarda boshidagi ortiqcha so'zlarni
        tashlab, oxirgi ma'noli nomni topishga harakat qiladi.
        """
        parts = (app or "").split()
        for start in range(len(parts)):
            candidate = " ".join(parts[start:])
            variants = [candidate]
            if candidate.endswith("ni") and len(candidate) > 4:
                variants.append(candidate[:-2].strip())
            for variant in variants:
                target = _APP_ALIASES.get(variant) or _APP_ALIASES.get(
                    variant.replace(" ", "")
                )
                if target:
                    return target, variant
        return None

    @staticmethod
    def _battery_level() -> int | None:
        try:
            import psutil

            battery = psutil.sensors_battery()
        except Exception:
            return None
        if battery is None:
            return None
        return int(round(battery.percent))

    @staticmethod
    def _try_calculate(text: str) -> LocalReply | None:
        norm = normalize(text)
        if not norm or not any(ch.isdigit() for ch in norm):
            return None
        if not any(cue in norm for cue in _MATH_CUES) and not re.search(
            r"\d\s*[*/]\s*\d", to_latin(text or "")
        ):
            return None

        # Operatorlarni saqlab qolish uchun normalize() emas, yengil
        # tozalashdan foydalanamiz.
        expression = to_latin(text or "").lower()
        expression = _APOSTROPHE_LIKE_RE.sub("'", expression)
        for word, symbol in sorted(
            _MATH_WORDS.items(), key=lambda item: len(item[0]), reverse=True
        ):
            expression = re.sub(
                rf"(?<!\w){re.escape(word)}(?!\w)", f" {symbol} ", expression
            )
        match = _EXPR_RE.search(expression)
        if not match:
            return None
        try:
            result = _SafeCalculator().evaluate(match.group(0))
        except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
            return None
        return LocalReply(
            text=f"Natija: {_format_number(result)}.",
            intent="calculate",
        )


_engine: LocalResponseEngine | None = None


def get_engine() -> LocalResponseEngine:
    """Bitta umumiy engine nusxasini qaytaradi (baza bir marta o'qiladi)."""
    global _engine
    if _engine is None:
        _engine = LocalResponseEngine()
    return _engine


def respond(text: str, now: datetime | None = None) -> LocalReply | None:
    """Qulaylik uchun modul darajasidagi funksiya."""
    return get_engine().respond(text, now=now)
