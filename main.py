
import hashlib
import logging
import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    ConversationHandler,
    filters,
)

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

CATALOG_LINK = "https://t.me/+q-cn7EyIfmpkNGZi"

NAME, PHONE, PRODUCT = range(3)
POST_NAME, POST_PRICE, POST_SIZES, POST_DESCRIPTION, POST_PHOTO = range(5)


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👟 Каталог", callback_data="catalog")],
        [InlineKeyboardButton("🛍 Замовити", callback_data="order")],
        [InlineKeyboardButton("☎️ Контакти", callback_data="contacts")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Вітаємо у магазині «Взуття на твої ніжки»! 💙💛\n"
        "Оберіть дію:",
        reply_markup=menu()
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if q.data == "catalog":
        catalog_keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "👟 Відкрити каталог товарів",
                url=CATALOG_LINK
            )
        ]])
        await context.bot.send_message(
            chat_id=q.from_user.id,
            text=(
                "👟 Наш каталог взуття 💙💛\n\n"
                "У каналі зібрані моделі з фото, цінами та розмірами. "
                "Оберіть товар і натисніть «🛍 Замовити» під публікацією."
            ),
            reply_markup=catalog_keyboard
        )

    elif q.data == "contacts":
        await context.bot.send_message(
            chat_id=q.from_user.id,
            text="☎️ Напишіть нам своє запитання.",
            reply_markup=menu()
        )

    elif q.data == "order":
        await context.bot.send_message(
            chat_id=q.from_user.id,
            text="Як вас звати?"
        )
        return NAME

    return ConversationHandler.END


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("Введіть номер телефону:")
    return PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["phone"] = update.message.text.strip()
    await update.message.reply_text("Яке взуття бажаєте замовити?")
    return PRODUCT


async def get_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ORDER_CHAT_ID:
        logging.error("Не налаштовано GROUP_ID або ADMIN_CHAT_ID")
        await update.message.reply_text(
            "Не вдалося передати замовлення. Спробуйте пізніше."
        )
    else:
        try:
            order_text = (
                "🛍 НОВЕ ЗАМОВЛЕННЯ\n\n"
                f"Ім'я: {context.user_data['name']}\n"
                f"Телефон: {context.user_data['phone']}\n"
                f"Товар: {update.message.text}\n"
                f"Telegram ID: {update.effective_user.id}"
            )
            await context.bot.send_message(
                chat_id=int(ORDER_CHAT_ID),
                text=order_text
            )
            await update.message.reply_text(
                "Дякуємо! Заявку передано магазину 💙💛"
            )
        except Exception:
            logging.exception("Помилка відправлення замовлення")
            await update.message.reply_text(
                "Не вдалося передати замовлення. Спробуйте пізніше."
            )

    context.user_data.clear()
    await update.message.reply_text("Головне меню:", reply_markup=menu())
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Дію скасовано.",
        reply_markup=menu()
    )
    return ConversationHandler.END


async def is_channel_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        await update.message.reply_text("У Render не задано CHANNEL_ID.")
        return False

    try:
        member = await context.bot.get_chat_member(
            chat_id=int(CHANNEL_ID),
            user_id=update.effective_user.id
        )
        if member.status not in ("administrator", "creator"):
            await update.message.reply_text(
                "Команда доступна лише адміністратору магазину."
            )
            return False
        return True

    except Exception:
        logging.exception("Не вдалося перевірити адміністратора каналу")
        await update.message.reply_text(
            "Не вдалося перевірити права. Переконайтеся, "
            "що бот є адміністратором каналу."
        )
        return False


async def post_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_channel_admin(update, context):
        return ConversationHandler.END

    context.user_data["new_product"] = {}
    await update.message.reply_text("Введіть назву товару:")
    return POST_NAME


async def post_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_product"]["name"] = update.message.text.strip()
    await update.message.reply_text("Введіть ціну (наприклад: 1299 грн):")
    return POST_PRICE


async def post_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_product"]["price"] = update.message.text.strip()
    await update.message.reply_text("Вкажіть доступні розміри:")
    return POST_SIZES


async def post_sizes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_product"]["sizes"] = update.message.text.strip()
    await update.message.reply_text("Напишіть короткий опис товару:")
    return POST_DESCRIPTION


async def post_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_product"]["description"] = update.message.text.strip()
    await update.message.reply_text("Тепер надішліть одне фото товару:")
    return POST_PHOTO


async def post_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    item = context.user_data.get("new_product", {})

    caption = (
        f"👟 {item.get('name', '')}\n"
        f"💰 Ціна: {item.get('price', '')}\n"
        f"📏 Розміри: {item.get('sizes', '')}\n\n"
        f"{item.get('description', '')}"
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("🛍 Замовити", callback_data="order")
    ]])

    try:
        await context.bot.send_photo(
            chat_id=int(CHANNEL_ID),
            photo=update.message.photo[-1].file_id,
            caption=caption,
            reply_markup=keyboard
        )
        await update.message.reply_text(
            "✅ Товар успішно опубліковано в каналі!",
            reply_markup=menu()
        )

    except Exception:
        logging.exception("Помилка публікації товару в канал")
        await update.message.reply_text(
            "Не вдалося опублікувати товар. Перевірте права бота в каналі."
        )

    context.user_data.pop("new_product", None)
    return ConversationHandler.END


def main():
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render")

    if not CHANNEL_ID:
        logging.warning("CHANNEL_ID не налаштований")

    if not ORDER_CHAT_ID:
        logging.warning("GROUP_ID або ADMIN_CHAT_ID не налаштований")

    external_url = "".join(
        os.getenv("RENDER_EXTERNAL_URL", "").split()
    )

    if not external_url.startswith("https://"):
        raise RuntimeError("RENDER_EXTERNAL_URL має бути HTTPS адресою")

    external_url = external_url.rstrip("/")
    port = int(os.getenv("PORT", "10000"))
    webhook_path = "telegram-webhook"
    webhook_url = f"{external_url}/{webhook_path}"
    secret = hashlib.sha256(TOKEN.encode("utf-8")).hexdigest()

    app = Application.builder().token(TOKEN).build()

    order = ConversationHandler(
        per_chat=False,
        entry_points=[
            CallbackQueryHandler(buttons, pattern="^order$")
        ],
        states={
            NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)
            ],
            PHONE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)
            ],
            PRODUCT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_product)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    publish = ConversationHandler(
        entry_points=[CommandHandler("post", post_start)],
        states={
            POST_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, post_name)
            ],
            POST_PRICE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, post_price)
            ],
            POST_SIZES: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, post_sizes)
            ],
            POST_DESCRIPTION: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    post_description
                )
            ],
            POST_PHOTO: [
                MessageHandler(filters.PHOTO, post_photo)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(order)
    app.add_handler(publish)
    app.add_handler(CallbackQueryHandler(buttons))

    logging.info("Запуск Telegram-магазину")

    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path=webhook_path,
        webhook_url=webhook_url,
        secret_token=secret,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
