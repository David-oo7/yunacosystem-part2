"""LRN javoblar bazasini TXT fayldan JSON formatiga import qiladi.

Manba: data/local_responses/Yuna_Local_Response_4000plus.txt (o'zgartirilmaydi)
Natija: data/local_responses/lrn_responses.json

Tekshiruvlar:
  - 20 ta kategoriya, har birida 200 ta javob (jami 4000);
  - global ID yagona (0001..4000);
  - matnlar bo'sh emas va exact dublikat yo'q;
  - near-duplicate juftliklar belgilanadi (o'chirilmaydi: matnlar noyob,
    faqat tuzilishi o'xshash variantlar).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "data" / "local_responses" / "Yuna_Local_Response_4000plus.txt"
DEFAULT_OUT = ROOT / "data" / "local_responses" / "lrn_responses.json"

# Kategoriya sarlavhasi -> intent (slug)
CATEGORY_INTENTS = {
    "SALOMLASHISH": "greeting",
    "XAYRLASHISH": "farewell",
    "HOL-AHVOL": "wellbeing",
    "MINNATDORCHILIK": "thanks",
    "KECHIRIM": "apology",
    "MAQTOV": "praise",
    "HAZIL": "humor",
    "ODDIY SAVOLLAR": "simple_questions",
    "TASDIQLASH": "confirmation",
    "RAD ETISH": "refusal",
    "HAYRAT": "surprise",
    "XURSANDCHILIK": "joy",
    "ZERIKISH": "boredom",
    "YORDAM": "help",
    "SUHBATNI DAVOM ETTIRISH": "continue_conversation",
    "SUHBAT BOSHLASH": "start_conversation",
    "JAVOB KUTISH": "waiting_answer",
    "TUSHUNMOVCHILIK": "misunderstanding",
    "KUNDALIK SUHBAT": "daily_chat",
    "EMOTSIONAL QO'LLAB-QUVVATLASH": "emotional_support",
}

_CATEGORY_RE = re.compile(r"^KATEGORIYA:\s*(.+?)\s*\|\s*(\d+)\s*TA JAVOB\s*$")
_ITEM_RE = re.compile(r"^(\d{4})\.\s+(.+?)\s*$")
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u2764]",
)
_FORMAL_RE = re.compile(r"\b(?:siz|sizga|sizni|sizning|sizda|qandaysiz|yaxshimisiz)\b", re.I)
_INFORMAL_RE = re.compile(r"\b(?:sen|senga|seni|sening|senda|qandaysan|yaxshimisan|senga)\b", re.I)


def normalize_text(text: str) -> str:
    """Near-duplicate solishtirish uchun matnni soddalashtiradi."""
    return re.sub(r"[^\w\s]", "", (text or "").lower(), flags=re.UNICODE).strip()


def parse_source(path: Path) -> tuple[list[dict], list[str]]:
    """TXT faylni o'qib javob yozuvlari va xatolar ro'yxatini qaytaradi."""
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    items: list[dict] = []
    categories: list[str] = []
    current: str | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        cat_match = _CATEGORY_RE.match(line)
        if cat_match:
            current = cat_match.group(1).strip()
            expected = int(cat_match.group(2))
            if current in categories:
                errors.append(f"{number}-satr: takroriy kategoriya {current}")
            categories.append(current)
            if expected != 200:
                errors.append(f"{number}-satr: {current} uchun 200 emas ({expected})")
            continue
        item_match = _ITEM_RE.match(line)
        if item_match:
            if current is None:
                errors.append(f"{number}-satr: javob kategoriyadan oldin kelgan")
                continue
            items.append({
                "id": item_match.group(1),
                "category_title": current,
                "text": item_match.group(2).strip(),
            })

    if len(categories) != len(CATEGORY_INTENTS):
        errors.append(
            f"Kategoriya soni {len(categories)}, kutilgan {len(CATEGORY_INTENTS)}"
        )
    for title in categories:
        if title not in CATEGORY_INTENTS:
            errors.append(f"Noma'lum kategoriya: {title}")
    if len(items) < 4000:
        errors.append(f"Javoblar soni {len(items)}, minimal talab 4000")
    return items, errors


def validate_items(items: list[dict]) -> tuple[dict[str, int], set[str], set[str]]:
    """ID va matn yagonaligini tekshiradi. (xatolar, dublikat matnlar, near-dup ID)."""
    errors: dict[str, int] = {}
    ids = [item["id"] for item in items]
    if len(ids) != len(set(ids)):
        errors["duplicate_ids"] = len(ids) - len(set(ids))
    texts = [normalize_text(item["text"]) for item in items]
    duplicates = {
        text for text in texts if text and texts.count(text) > 1
    }
    for index, item in enumerate(items):
        if not item["text"]:
            errors["empty_text"] = errors.get("empty_text", 0) + 1

    # Near-duplicate: bir kategoriya ichida 0.95 dan yuqori o'xshashlik.
    near_ids: set[str] = set()
    near_pairs = 0
    by_category: dict[str, list[dict]] = {}
    for item in items:
        by_category.setdefault(item["category_title"], []).append(item)
    for group in by_category.values():
        for i in range(len(group)):
            left = group[i]
            for j in range(i + 1, len(group)):
                right = group[j]
                if abs(len(left["text"]) - len(right["text"])) > 12:
                    continue
                ratio = SequenceMatcher(None, left["text"], right["text"]).ratio()
                if ratio >= 0.95:
                    near_pairs += 1
                    near_ids.add(left["id"])
                    near_ids.add(right["id"])
    errors["near_duplicate_pairs"] = near_pairs
    return errors, duplicates, near_ids


def style_meta(text: str) -> dict:
    """Matn uslubi haqida metadata."""
    words = text.split()
    if _FORMAL_RE.search(text):
        tone = "formal"
    elif _INFORMAL_RE.search(text):
        tone = "informal"
    else:
        tone = "neutral"
    if len(words) <= 8:
        length = "short"
    elif len(words) <= 14:
        length = "medium"
    else:
        length = "long"
    return {
        "tone": tone,
        "length": length,
        "words": len(words),
        "emoji": bool(_EMOJI_RE.search(text)),
    }


def import_responses(source: Path, out: Path) -> dict:
    """TXT ni import qilib JSON yozadi va statistika qaytaradi."""
    items, errors = parse_source(source)
    if errors:
        raise ValueError("Manba fayl xatolari:\n" + "\n".join(errors))
    problems, duplicates, near_ids = validate_items(items)

    by_category: dict[str, list[dict]] = {}
    for item in items:
        title = item["category_title"]
        intent = CATEGORY_INTENTS[title]
        by_category.setdefault(title, []).append(item)
        item["category"] = intent
        item["intent"] = intent
        item["lang"] = "uz"
        item.update(style_meta(item["text"]))
        item["near_duplicate"] = item["id"] in near_ids
        item["time_hint"] = "any"

    categories = []
    per_category: dict[str, int] = {}
    for title in CATEGORY_INTENTS:
        group = by_category.get(title, [])
        per_category[CATEGORY_INTENTS[title]] = len(group)
        if len(group) != 200:
            raise ValueError(f"{title}: 200 ta javob kerak, topildi {len(group)}")
        categories.append({
            "title": title,
            "intent": CATEGORY_INTENTS[title],
            "count": len(group),
        })

    sorted_items = sorted(items, key=lambda entry: int(entry["id"]))
    payload = {
        "version": 1,
        "source": source.name,
        "language": "uz",
        "total": len(sorted_items),
        "categories": categories,
        "stats": {
            "total": len(sorted_items),
            "unique_ids": len({entry["id"] for entry in sorted_items}),
            "unique_texts": len({normalize_text(entry["text"]) for entry in sorted_items}),
            "exact_duplicates": len(duplicates),
            "duplicate_ids": problems.get("duplicate_ids", 0),
            "near_duplicate_pairs": problems.get("near_duplicate_pairs", 0),
            "near_duplicate_flagged": len(near_ids),
            "per_category": per_category,
        },
        "responses": sorted_items,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    tmp.replace(out)
    return payload["stats"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LRN 4000 javobni import qilish")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        stats = import_responses(args.source, args.out)
    except (OSError, ValueError) as exc:
        print(f"XATO: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
