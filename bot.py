"""
Blackjack Duel — Telegram Bot
Запуск: python bot.py
"""

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes
import httpx

# ══════════════════════════════════════════════════
#  НАЛАШТУВАННЯ — заповни після деплою на Railway
# ══════════════════════════════════════════════════
BOT_TOKEN  = "ВАШ_ТОКЕН_ВІД_BOTFATHER"
# Railway дасть URL типу: https://blackjack-duel-production.up.railway.app
RAILWAY_URL = "https://ВАШ_ПРОЕКТ.up.railway.app"

SERVER_URL = RAILWAY_URL                        # REST API
WEBAPP_URL = f"{RAILWAY_URL}/static"           # де лежить index.html
# ══════════════════════════════════════════════════

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def webapp_btn(label: str, room_id: str, tg_id: str):
    url = f"{WEBAPP_URL}/index.html?room={room_id}&tg_id={tg_id}"
    return InlineKeyboardButton(label, web_app=WebAppInfo(url=url))


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "♠️ *Blackjack Дуель* ♠️\n\n"
        "Два гравці роблять ставки — переможець забирає банк!\n\n"
        "🆕 /create — створити кімнату\n"
        "🚪 /join `КОД` — приєднатись до кімнати\n"
        "❓ /help — правила",
        parse_mode="Markdown"
    )


async def create_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(f"{SERVER_URL}/rooms/create", json={
                "tg_id": str(user.id),
                "name": user.first_name
            })
        data = r.json()
    except Exception as e:
        await update.message.reply_text(f"❌ Сервер недоступний: {e}")
        return

    room_id = data["room_id"]
    kb = [[webapp_btn("🃏 Відкрити гру", room_id, str(user.id))]]
    await update.message.reply_text(
        f"✅ Кімнату створено!\n\n"
        f"🔑 Код кімнати: `{room_id}`\n\n"
        f"Надішли другу:\n"
        f"`/join {room_id}`\n\n"
        f"Коли друг приєднається — натисни кнопку нижче 👇",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb)
    )


async def join_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not ctx.args:
        await update.message.reply_text("Використання: `/join КОД_КІМНАТИ`", parse_mode="Markdown")
        return

    room_id = ctx.args[0].upper()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(f"{SERVER_URL}/rooms/join", json={
                "room_id": room_id,
                "tg_id": str(user.id),
                "name": user.first_name
            })
        data = r.json()
    except Exception as e:
        await update.message.reply_text(f"❌ Сервер недоступний: {e}")
        return

    if "error" in data:
        await update.message.reply_text(f"❌ {data['error']}")
        return

    opponent = data["opponent"]
    kb = [[webapp_btn("🃏 Відкрити гру", room_id, str(user.id))]]
    await update.message.reply_text(
        f"⚔️ Ви приєднались до кімнати `{room_id}`!\n"
        f"Суперник: *{opponent}*\n\n"
        f"Натисни кнопку щоб почати 👇",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb)
    )


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🃏 *Правила Blackjack Дуель:*\n\n"
        "1. Обидва гравці роблять ставки\n"
        "2. Кожен грає проти дилера\n"
        "3. Якщо обидва побили дилера — порівнюються між собою\n"
        "4. Хто набрав більше (≤21) — забирає *весь банк*!\n"
        "5. При нічиї — ставки повертаються\n\n"
        "💰 Старт: $1000\n"
        "💀 Хто програє весь баланс — програв гру\n\n"
        "/create — нова кімната\n"
        "/join КОД — приєднатись",
        parse_mode="Markdown"
    )


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start",  start))
    app.add_handler(CommandHandler("create", create_cmd))
    app.add_handler(CommandHandler("join",   join_cmd))
    app.add_handler(CommandHandler("help",   help_cmd))
    logger.info("Бот запущено...")
    app.run_polling()


if __name__ == "__main__":
    main()
