# O'quvchilardan Test Olish Telegram Boti

Python (`aiogram 3`, `aiosqlite`, `openpyxl`) yordamida yaratilgan mavzular va aralash (random) test olish Telegram boti.

## Asosiy imkoniyatlar

- **Avtomatik identifikatsiya:** O'quvchining Telegramdagi ism-familiyasi, `@username` va Telegram ID raqami avtomatik saqlanadi.
- **Admin panel (bot ichida):**
  - Mavzular yaratish, tahrirlash (nomi, savol vaqti, aralashtirish), faol/nofaol qilish, o'chirish
  - Savollarni qo'lda qo'shish (izohi bilan)
  - Savollarni **Excel (`.xlsx`)** yoki **CSV (`.csv`)** fayldan ommaviy yuklash (`Savol | A | B | C | D | To'g'ri javob | Izoh`)
  - Tayyor **Excel shablon** yuklab olish
  - Natijalarni **Excel (`.xlsx`)** formatida eksport qilish (barcha testlar yoki bitta mavzu bo'yicha)
- **Test jarayoni:**
  - Istalgan mavzuni tanlash yoki barcha faol mavzulardan **🎲 Aralash test** (o'quvchi nechta savol ishlashini o'zi kiritadi)
  - Savol va A/B/C/D variantlarni aralashtirish (random)
  - Har bir savol uchun jonli taymer (standart 60 soniya — belgilamasa xato hisoblanib keyingi savolga o'tadi)
  - Variant belgilanganda darhol yashil (`🟢`) / qizil (`🔴`) ko'rsatish
  - Test yakunida barcha savollar tahlili (belgilangan javob, to'g'ri javob va izoh)

## VPS serverga o'rnatish (Ubuntu / Debian)

1. Loyihani serverga klon qiling:
   ```bash
   git clone <GITHUB_REPO_URL>
   cd <REPO_PAPKASI>
   ```
2. Virtual muhit va kutubxonalarni o'rnating:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. `.env` faylini yarating:
   ```bash
   cp .env.example .env
   nano .env
   ```
   `BOT_TOKEN` va `ADMIN_IDS` qiymatlarini kiriting.
4. *(Agar oldingi webhook ulangan bo'lsa, `bot.py` ishga tushganda avtomatik o'chiradi).*
5. Doimiy 24/7 ishlashi uchun `systemd` xizmatini yarating (`/etc/systemd/system/testbot.service`):
   ```ini
   [Unit]
   Description=Telegram Test Bot
   After=network.target

   [Service]
   User=root
   WorkingDirectory=/root/telegram-bot
   ExecStart=/root/telegram-bot/.venv/bin/python bot.py
   Restart=always
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```
   *(Yuqoridagi `/root/telegram-bot` yo'lini o'zingizning papka yo'lingizga moslang).*
6. Xizmatni yoqing va ishga tushiring:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now testbot
   sudo systemctl status testbot
   ```
