"""Uzunlik-bilan-jamlangan (length-prefixed) JSON freyming protokoli.

Har bir xabar: 4 baytlilik katta-endian uzunlik + UTF-8 JSON matni.
Maksimal freym hajmi 32 MiB (katta fayllar base64 orqali shu chegarada).

Xabar turlari (`kind` maydoni bilan ajratiladi):
  HELLO      {token, device_id, name}          - agent -> hub, ulanish salomi
  HELLO_ACK  {ok, reason}                      - hub -> agent, javob
  HEARTBEAT  {}                                - agent -> hub, tiriklik belgisi
  TOOL_REQ   {req_id, name, arguments, user_id}- hub -> agent, tool buyrug'i
  TOOL_RESP  {req_id, result, files:[{name,b64}]} - agent -> hub, natija
  ERR        {req_id?, reason}                 - istalgan tomondan xato
"""
import asyncio
import json
import struct

# Bitta freymning maksimal hajmi (32 MiB). Undan kattasi rad etiladi.
MAX_FRAME_BYTES = 32 * 1024 * 1024
_HEADER = struct.Struct(">I")

# Xabar turlari (doimiy nomlar - xato yozishdan saqlaydi).
KIND_HELLO = "HELLO"
KIND_HELLO_ACK = "HELLO_ACK"
KIND_HEARTBEAT = "HEARTBEAT"
KIND_TOOL_REQ = "TOOL_REQ"
KIND_TOOL_RESP = "TOOL_RESP"
KIND_ERR = "ERR"

# --- Mobil mijoz (telefon) uchun qo'shimcha xabar turlari ---
# Mobil ham HELLO orqali ulanadi (role='mobile'), lekin undan qo'shimcha:
#   CHAT_REQ        {text, user_id}             - mobil -> hub, AI so'rovi
#   CHAT_RESP       {req_id, result, needs_confirmation?, client_actions?, files?}
#                                                 - hub -> mobil, javob
#   FILE_UPLOAD     {req_id, name, b64}         - mobil -> hub, laptopga fayl
#   FILE_ACK        {req_id, ok, path?, reason?}- hub -> mobil
#   CONFIRM         {confirmation_id, approved} - mobil -> hub, xavfli tasdiq
# (Olib tashlangan: MOBILE_TOOL_REQ/RESP - telefonni masofadan boshqaruvchi
#  mobile_* amallari. Mobil ilova artiq TCP hub'ga ulanmaydi, telefon
#  amallari telefon ichida (mahalliy) bajariladi.)
KIND_CHAT_REQ = "CHAT_REQ"
KIND_CHAT_RESP = "CHAT_RESP"
KIND_FILE_UPLOAD = "FILE_UPLOAD"
KIND_FILE_ACK = "FILE_ACK"
KIND_CONFIRM = "CONFIRM"

# --- Mobil -> Hub: ODDIY laptop buyruqlari (LLM orchestratorsiz) ---
# Mobil o'zi AI provayderga ulanadi (AI suhbat hub'siz), lekin laptopda
# oddiy amalni bajarish uchun shu xabarni yuboradi. Hub bu tool'ni to'g'ridan
# to'g'ri execute_tool orqali bajaradi (mahalliy LLM'siz).
#   LAPTOP_CMD       {req_id, name, arguments, user_id} - mobil -> hub
#   LAPTOP_CMD_RESP  {req_id, result}                   - hub -> mobil
KIND_LAPTOP_CMD = "LAPTOP_CMD"
KIND_LAPTOP_CMD_RESP = "LAPTOP_CMD_RESP"

# --- Mobil <-> Hub: ikki tomonlama xotira/sozlama sinxroni (P3) ---
# Mahalliy Room (telefon) va Windows `memory/db.py` o'rtasida oddiy
# last-write-wins modelida sinxron: telefon o'zgarishlarni ITARADI (push),
# serverdagi ma'lumotni OLADI (pull). Javoblar SYNC_ACK bilan qaytadi.
#   MEM_PULL       {req_id, user_id}                     - mobil -> hub (so'rov)
#   MEM_PUSH       {req_id, user_id, memories:[...], facts:[...]}  - mobil -> hub
#   CONV_PUSH      {req_id, user_id, messages:[{role,content}]}     - mobil -> hub
#   SETTINGS_PULL  {req_id, user_id}                     - mobil -> hub
#   SETTINGS_PUSH  {req_id, user_id, settings:{k:v}}     - mobil -> hub
#   SYNC_ACK       {req_id, ok, pulled?, saved?, reason?}- hub -> mobil
KIND_MEM_PULL = "MEM_PULL"
KIND_MEM_PUSH = "MEM_PUSH"
KIND_CONV_PUSH = "CONV_PUSH"
KIND_SETTINGS_PULL = "SETTINGS_PULL"
KIND_SETTINGS_PUSH = "SETTINGS_PUSH"
KIND_SYNC_ACK = "SYNC_ACK"

# --- Xavfsizlik (P7): qurilma revoke / SECURITY_LOG ---
#   DEVICE_REVOKED  {device_id, reason}  - hub -> mobil, qurilma bekor qilindi
#                                            (mobil tokenini yopish/bekatish uchun).
KIND_DEVICE_REVOKED = "DEVICE_REVOKED"


class ProtocolError(Exception):
    """Protokol buzilganda (juda katta freym / yaroqsiz JSON) ko'tariladi."""


async def write_msg(writer: asyncio.StreamWriter, obj: dict) -> None:
    """Objektni length-prefixed JSON ko'rinishida yozadi va flush qiladi."""
    payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_FRAME_BYTES:
        raise ProtocolError(
            f"xabar hajmi {len(payload)} bayt - chegaradan ({MAX_FRAME_BYTES}) katta"
        )
    writer.write(_HEADER.pack(len(payload)) + payload)
    await writer.drain()


async def read_msg(reader: asyncio.StreamReader) -> dict | None:
    """Bitta length-prefixed JSON xabarni o'qiydi.
    Oqim tugasa (EOF) None qaytaradi. Freym hajmi yaroqsiz bo'lsa
    ProtocolError ko'taradi (uloqni yopish uchun)."""
    header = await _read_header(reader)
    if header is None:
        return None
    (length,) = _HEADER.unpack(header)
    if length > MAX_FRAME_BYTES:
        raise ProtocolError(f"freym hajmi ruxsat etilgandan katta: {length}")
    body = await reader.readexactly(length)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ProtocolError(f"yaroqsiz JSON: {e}") from e


async def _read_header(reader: asyncio.StreamReader) -> bytes | None:
    """4 baylli bosh qismni o'qiydi; EOF bo'lsa None (uloq yopildi)."""
    try:
        return await reader.readexactly(4)
    except asyncio.IncompleteReadError:
        # Hech narsa o'qilmagan holda uzilsa - EOF deb hisoblaymiz.
        if not reader.at_eof():
            raise
        return None
