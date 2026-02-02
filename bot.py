import os
import logging
import csv
import re
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, types
from aiogram.types import ContentType
from aiogram.utils import executor

# ====== SOZLAMALAR ======
# Tokenni kodga yozib qo'ymang. VS Code / hostingda ENV ga qo'ying:
# Windows PowerShell (vaqtincha):
#   setx BOT_TOKEN "PASTE_TOKEN_HERE"
# Keyin terminalni qayta ochib ishga tushiring.
API_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# ADMIN ID (sizniki)
ADMIN_ID = 5012784952

# ====== LOGLARNI CSV GA SAQLASH ======
LOG_FILE = "suspicious_log.csv"

# ====== LOGGER SOZLAMALARI ======
logging.basicConfig(level=logging.INFO)

if not API_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi. Environment (ENV) ga BOT_TOKEN ni qo'ying.")

# ====== BOT VA DISPETCHER ======
bot = Bot(token=API_TOKEN)
dp = Dispatcher(bot)

# ====== Username o'zgarishlarini to'g'ri kuzatish uchun saqlash ======
# format: { user_id: {"last": last_username, "changes": [datetime, ...]} }
user_username_changes = {}


# ====== Yordamchi funktsiyalar ======
def log_suspicious(action, user: types.User, chat: types.Chat, text=None):
    """Shubhali harakatni CSV faylga va admin chatga yozish"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    username = user.username or "NoUsername"
    user_id = user.id
    chat_title = chat.title or "PrivateChat"
    chat_id = chat.id
    log_line = [now, action, str(user_id), username, str(chat_id), chat_title, text or ""]

    # CSV ga yozish
    try:
        with open(LOG_FILE, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(log_line)
    except Exception as e:
        logging.error(f"CSV ga yozishda xatolik: {e}")

    # Adminga xabar matni
    msg = (
        f"🚩 <b>Shubhali harakat aniqlandi</b>\n"
        f"Vaqti: {now}\n"
        f"Harakat: {action}\n"
        f"Guruh: {chat_title}\n"
        f"Foydalanuvchi: @{username} (ID: {user_id})\n"
    )
    if text:
        msg += f"Qo‘shimcha: {text}\n"
    return msg


def is_plastic_card(text: str) -> bool:
    """Matnda 16 xonali plastik karta raqami borligini aniqlash"""
    # 16 xonali raqam ketma-ketligi (oraliqsiz)
    pattern = r"\b\d{16}\b"
    return bool(re.search(pattern, text))


def is_requesting_money(text: str) -> bool:
    """Pul so‘rashni aniqlash uchun oddiy kalit so‘zlar"""
    keywords = [
        "pul yubor", "qarz", "to'lov", "naqd", "bank kartasi", "hisob raqam",
        "karta raqam", "so'rayman", "bering", "yordam bering", "transfer"
    ]
    lowered = text.lower()
    return any(kw in lowered for kw in keywords)


def check_username_change(user: types.User) -> bool:
    """
    Username 24 soat ichida 2 martadan ko'p o'zgarganmi?
    True bo'lsa: alert beriladi.
    """
    now = datetime.now()
    rec = user_username_changes.get(user.id)

    if rec is None:
        # birinchi marta ko'rish
        user_username_changes[user.id] = {"last": user.username, "changes": []}
        return False

    last_username = rec.get("last")
    current_username = user.username  # None bo'lishi mumkin
    changes = rec.get("changes", [])

    # faqat 24 soat ichidagilarni qoldiramiz
    changes = [t for t in changes if t > now - timedelta(hours=24)]

    # username haqiqatan o'zgargan bo'lsagina change qo'shamiz
    if current_username != last_username:
        changes.append(now)

    # recni yangilab qo'yamiz
    rec["last"] = current_username
    rec["changes"] = changes
    user_username_changes[user.id] = rec

    return len(changes) > 2


# ====== BOT HANDLERLARI ======
@dp.message_handler(content_types=ContentType.ANY)
async def monitor_messages(message: types.Message):
    user = message.from_user
    chat = message.chat
    text = message.text or ""

    # Faqat guruh va superguruhlarda ishlaymiz
    if chat.type not in ["group", "supergroup"]:
        return

    alert_msgs = []

    # 1. .apk fayl yuborish
    if message.document and message.document.file_name:
        if message.document.file_name.lower().endswith(".apk"):
            alert_msgs.append("APK formatdagi fayl yuborildi")

    # 2. Pul so‘rashga o‘xshash xabar
    if text and is_requesting_money(text):
        alert_msgs.append("Pul so‘rash mazmunidagi xabar")

    # 3. Plastik karta raqami aniqlash
    if text and is_plastic_card(text):
        alert_msgs.append("16 xonali plastik karta raqami aniqlandi")

    # 4. Username o'zgarishini to'g'ri tekshirish
    if check_username_change(user):
        alert_msgs.append("Username 24 soatda 2 martadan ko‘p o‘zgartirildi")

    # Agar shubhali harakatlar topilsa, admin chatga yuborish
    if alert_msgs:
        for alert in alert_msgs:
            log_msg = log_suspicious(alert, user, chat, text)
            try:
                await bot.send_message(ADMIN_ID, log_msg, parse_mode="HTML")
            except Exception as e:
                logging.error(f"Adminga xabar yuborishda xatolik: {e}")

            logging.info(
                f"Shubhali harakat: {alert} - foydalanuvchi @{user.username} (ID: {user.id})"
            )


# ====== BOTNI ISHGA TUSHIRISH ======
if __name__ == "__main__":
    executor.start_polling(dp, skip_updates=True)
