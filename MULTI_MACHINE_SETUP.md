# Ko'p laptopni boshqarish (Hub + Agent, Tailscale orqali)

Ushbu hujjat YUNA'ni **bitta admin (hub) laptop**dan **boshqa laptoplarni**
Telegram orqali boshqarish uchun qanday o'rnatishni ko'rsatadi.

## Arxitektura (qisqacha)

- **Hub** — admin laptop. Telegram botni yagona poll qiladi, LLM kalitlariga ega
  va boshqa laptoplarga buyruq yuboradi.
- **Agent** — boshqa har bir laptop. Telegram va LLM kalitlari **yo'q**. Hub'ga
  **chiquvchi (outbound)** TCP ulanish ochadi va kelgan buyruqlarni mahalliy bajaradi.
- **Tarmoq** — Tailscale (WireGuard bilan shifrlangan mesh). Barcha mashinalar bitta
  tailnet'da bo'ladi; hub o'zining barqaror `100.x` IP'sida tinglaydi. LAN va internetda
  bir xil ishlaydi, port-forward talab qilmaydi.

## 1-qadam: Tailscale'ni barcha mashinalarga o'rnatish

1. Har bir laptopga [Tailscale](https://tailscale.com/download/windows) o'rnating.
2. Bir xil hisobga (Microsoft/Google/...) kiring, shunda hammasi bitta tailnet'da bo'ladi.
3. Admin (hub) laptopda Tailscale IP'sini oling:
   ```powershell
   tailscale ip -4
   ```
   Bu manzil (masalan `100.101.102.103`) keyin `HUB_HOST` ga yoziladi.

## 2-qadam: Ushbu loyihani har bir laptopga oling

Loyiha papkasini (masalan git clone yoki nusxa) har bir laptopga joylashtiring,
so'ng **har birida** o'rnatish skriptini ishga tushiring:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_machine.ps1
```

Skript rolni so'raydi:
- Admin laptop uchun **1 (hub)**,
- Boshqa laptoplar uchun **2 (agent)**.

## 3-qadam: Umumiy maxfiy kalit (AGENT_TOKEN)

Hub'da skript sizdan `AGENT_TOKEN` so'raydi (bo'sh qoldirsangiz avtomatik yaratadi).
Xuddi shu kalitni **har bir agent**'ning `.env`'idagi `AGENT_TOKEN` ga ham yozing.
Qo'lda yaratish uchun:

```powershell
python -c "import secrets;print(secrets.token_hex(32))"
```

## 4-qadam: `.env` sozlamalari

### Hub (admin laptop) `.env`:
```
AELIRA_ROLE=hub
DEVICE_NAME=Admin-laptop
AGENT_TOKEN=<yuqoridagi kalit>
TELEGRAM_BOT_TOKEN=<bot token>
ALLOWED_USER_IDS=<faqat admin ID>
OPENROUTER_API_KEY=<LLM kaliti>   # yoki GEMINI/GROQ
# HUB_HOST agent'lar uchun; hub'da bo'sh qolaveradi
```

### Agent (har bir boshqa laptop) `.env`:
```
AELIRA_ROLE=agent
DEVICE_NAME=Office-laptop
HUB_HOST=100.101.102.103     # admin laptopning Tailscale IP'si
HUB_PORT=8790
AGENT_TOKEN=<hub bilan bir xil kalit>
# Telegram va LLM kalitlari TALAB ETILMAYDI
```

## 5-qadam: Ishga tushirish

- **Hub:** `python main.py` (yoki `scripts\run_bot.bat` / `Yuna_Start.exe`).
  Hub avtomatik ravishda fon TCP server'ini `0.0.0.0:8790` da ochadi va Telegram'ni
  poll qiladi.
- **Agent:** `scripts\run_agent.bat` yoki oddiy `python main.py`
  (`AELIRA_ROLE=agent` bo'lsa, o'zi agent rejimida ketadi va autostart ham shu rol bilan ishlaydi).

## 6-qadam: Telegram orqali boshqarish

Botda yangi buyruqlar:

- `/devices` — barcha qurilmalar ro'yxati (Local + har bir agent, holati bilan).
- `/use <raqam yoki nom>` — faol boshqariladigan qurilmani tanlash.
  Masalan `/use 2` yoki `/use Office-laptop`.
- `/local` — buyruqlarni yana admin laptopning o'zida bajarishga qaytish.

Tanlangandan so'ng, har bir buyruq (`ekrandan skrinshot ol`, fayl top, terminal,
dastur oching va h.k.) **maqsad laptopda** bajariladi. Skrinshot/fayl natijalari
Telegram'ga yetkazib beriladi. Faol qurilma javoblarning oldida `📟 [Nom]` ko'rinishida
ko'rsatiladi.

## 7-qadam: Telefondan ulanish (Yuna Launcher ↔ laptop, Tailscale orqali)

Yuna Launcher (Android) ilovasi ham xuddi shu hub'ga **mobil mijoz** (`role=mobile`)
sifatida ulana oladi. Shunda telefonda so'ralgan umumiy savollar laptopdagi
kuchli Aelira orchestrator'iga yuboriladi va javob telefonga qaytadi.

**Shartlar (hub/laptop tomonda):**
1. Hub ishlab turishi kerak: `python main.py` (`AELIRA_ROLE=hub`), port `8790`.
2. `.env`'da `ALLOWED_USER_IDS` ichida telefon foydalanuvchisining Telegram ID'si
   bo'lishi kerak (hub faqat ro'yxatdagi `user_id`larni qabul qiladi).
3. `AGENT_TOKEN` — telefon bilan bir xil bo'ladi.

**Telefon tomonida (Yuna Launcher → Sozlamalar → AI provayder → "Laptop assistant
(Tailscale)"):**
- **Laptop orqali javob** tugmachasini yoqing.
- **Laptop manzili** — hub laptopning Tailscale IP'si (`tailscale ip -4`, masalan
  `100.101.102.103`).
- **Port** — `8790` (standart).
- **User ID** — hub `.env`'dagi `ALLOWED_USER_IDS` ro'yxatidagi Telegram ID.
- **Hub tokeni** — `AGENT_TOKEN` bilan aynan bir xil kalit (shifrlab saqlanadi,
  loglarga chiqmaydi).
- **"Laptop bilan bog'lanishni sinash"** — HELLO salomini yuborib, token/manzil
  to'g'riligini tekshiradi (katta AI so'rovi qilinmaydi, tez va bepul).

Keyin oddiy savol yozganingizda (masalan "kompyuterda nimalar bo'layapti?"),
javob manbai `Laptop (Tailscale)` deb belgilanadi. Mahalliy buyruqlar (ilova ochish,
soat, salom) avval telefonning o'zida bajariladi — ular laptopga ketmaydi.

> Izoh: token sozlanmagan yoki Tailscale esa bo'lmasa, Yuna halol xabar beradi va
> soxta javob uydirmaydi (yoqilgan bo'lsa telefonning o'z AI provayderiga qaytadi).

## Xavfsizlik modeli

- Agentlarda Telegram va LLM kalitlari **yo'q** — ular faqat hub buyruqlarini bajaradi.
- Agent `AGENT_TOKEN` mos kelmasa ulanish rad etiladi.
- Faqat `ALLOWED_USER_IDS` dagi admin buyruq bera oladi; xavfli amallar hub'dagi
  tasdiq (safety) tugmasidan o'tgach agent'ga yuboriladi.
- Trafik Tailscale (WireGuard) ichida shifrlangan.

## Oddiy muammolarni bartaraf etish

- **Agent ko'rinmayapti (`/devices` da):** agent `.env`'idagi `HUB_HOST`/`AGENT_TOKEN`
  ni tekshiring; ikkala mashina ham Tailscale'da "Connected" ekanini tasdiqlang.
- **Ulanish (connection refused):** hub `python main.py` orqali ishlayaptimi, porti
  `8790` ekanini tekshiring.
- **Tailscale'siz mahalliy tarmoq (LAN) da ishlatsangiz:** Windows Defend firewall'da
  hub uchun `8790` portiga kirish ruxsatini bering (Tailscale ishlatilsa bu shart emas,
  chunki interfeys ishonchli hisoblanadi).
