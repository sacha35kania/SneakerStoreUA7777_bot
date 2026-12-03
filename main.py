
import asyncio
import hashlib
import logging
import os

from supabase import create_client
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import RetryAfter
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = "".join(os.getenv("BOT_TOKEN", "").split())
CHANNEL_ID = os.getenv("CHANNEL_ID", "").strip()
ORDER_CHAT_ID = (
    os.getenv("GROUP_ID", "").strip()
    or os.getenv("ADMIN_CHAT_ID", "").strip()
)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()

supabase = (
    create_client(SUPABASE_URL, SUPABASE_KEY)
    if SUPABASE_URL and SUPABASE_KEY
    else None
)

CATALOG_LINK = "https://t.me/+q-cn7EyIfmpkNGZi"

NAME, PHONE, PRODUCT, CHOOSE_PRODUCT, CHOOSE_SIZE, QUANTITY, CONFIRM = range(7)


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👟 Каталог", callback_data="catalog")],
        [InlineKeyboardButton("🛍 Замовити", callback_data="order")],
        [InlineKeyboardButton("☎️ Контакти", callback_data="contacts")],
    ])


def sync_bot_user(user, phone=None):
    if not supabase or user is None:
        return

    try:
        full_name = " ".join(
            part for part in [user.first_name, user.last_name] if part
        ).strip()

        data = {
            "telegram_id": user.id,
            "username": user.username,
            "full_name": full_name or None,
        }

        if phone:
            data["phone"] = phone

        supabase.table("bot_users").upsert(
            data,
            on_conflict="telegram_id",
        ).execute()

    except Exception:
        logging.exception("Помилка збереження користувача")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sync_bot_user(update.effective_user)

    await update.message.reply_text(
        "Вітаємо у магазині «Взуття на твої ніжки»! 💙💛\n"
        "Оберіть дію:",
        reply_markup=menu(),
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if q.data == "catalog":
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "👟 Відкрити каталог товарів",
                url=CATALOG_LINK,
            )
        ]])

        await context.bot.send_message(
            chat_id=q.from_user.id,
            text=(
                "👟 Наш каталог взуття 💙💛\n\n"
                "Тут зібрані моделі з фото, цінами та розмірами.\n"
                "Щоб оформити замовлення, поверніться до бота."
            ),
            reply_markup=keyboard,
        )

    elif q.data == "contacts":
        await context.bot.send_message(
            chat_id=q.from_user.id,
            text="☎️ Напишіть нам своє запитання.",
            reply_markup=menu(),
        )


async def begin_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    context.user_data.clear()

    await q.message.reply_text("Як до вас звертатися? Введіть ім'я:")
    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()

    if not name:
        await update.message.reply_text("Введіть своє ім'я:")
        return NAME

    context.user_data["name"] = name

    await update.message.reply_text("Введіть номер телефону:")
    return PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = (update.message.text or "").strip()

    if not phone:
        await update.message.reply_text("Введіть номер телефону:")
        return PHONE

    context.user_data["phone"] = phone
    sync_bot_user(update.effective_user, phone=phone)

    await update.message.reply_text(
        "Введіть назву взуття, яке бажаєте замовити:"
    )
    return PRODUCT


async def get_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not supabase:
        await update.message.reply_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

    search_text = (update.message.text or "").strip()

    if not search_text:
        await update.message.reply_text("Введіть назву товару:")
        return PRODUCT

    try:
        result = (
            supabase.table("products")
            .select("id,name,price,stock,size,image_url")
            .eq("is_active", True)
            .ilike("name", f"%{search_text}%")
            .limit(10)
            .execute()
        )

        products = result.data or []

        if not products:
            await update.message.reply_text(
                "Не знайшов товар. Спробуйте іншу назву:"
            )
            return PRODUCT

        keyboard = []

        for item in products:
            keyboard.append([InlineKeyboardButton(
                f"{item['name']} — {float(item.get('price') or 0):.2f} грн",
                callback_data=f"prod:{item['id']}",
            )])

        keyboard.append([
            InlineKeyboardButton(
                "❌ Скасувати",
                callback_data="cancel_order",
            )
        ])

        await update.message.reply_text(
            "Оберіть товар:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return CHOOSE_PRODUCT

    except Exception:
        logging.exception("Помилка пошуку товару")
        await update.message.reply_text(
            "Помилка пошуку. Спробуйте ще раз."
        )
        return PRODUCT
