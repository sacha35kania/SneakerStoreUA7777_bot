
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
GROUP_ID = os.getenv("GROUP_ID", "").strip()

NAME, PHONE, PRODUCT = range(3)


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👟 Каталог", callback_data="catalog")],
        [InlineKeyboardButton("🛍 Замовити", callback_data="order")],
        [InlineKeyboardButton("☎️ Контакти", callback_data="contacts")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Вітаємо у Sneaker Store Ukraine! 💙💛\n"
        "Оберіть дію:",
        reply_markup=menu()
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if q.data == "catalog":
        await q.message.reply_text(
            "👟 Каталог взуття скоро буде доступний!",
            reply_markup=menu()
        )

    elif q.data == "contacts":
        await q.message.reply_text(
            "☎️ Напишіть нам своє запитання.",
            reply_markup=menu()
        )

    elif q.data == "order":
        await q.message.reply_text("Як вас звати?")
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
    if not GROUP_ID:
        logging.error("GROUP_ID не налаштований")
        await update.message.reply_text(
            "Не вдалося передати замовлення. "
            "Спробуйте пізніше."
        )
    else:
        try:
            group_id = int(GROUP_ID)

            order_text = (
                "🛍 НОВЕ ЗАМОВЛЕННЯ\n\n"
                f"Ім'я: {context.user_data['name']}\n"
                f"Телефон: {context.user_data['phone']}\n"
                f"Товар: {update.message.text}\n"
                f"Telegram ID: {update.effective_user.id}"
            )

            await context.bot.send_message(
                chat_id=group_id,
                text=order_text
            )

            await update.message.reply_text(
                "Дякуємо! Заявку передано магазину 💙💛"
            )

        except Exception:
            logging.exception("Помилка відправлення замовлення")
            await update.message.reply_text(
                "Не вдалося передати замовлення. "
                "Спробуйте пізніше."
            )

    context.user_data.clear()

    await update.message.reply_text(
        "Головне меню:",
        reply_markup=menu()
    )

    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Замовлення скасовано.",
        reply_markup=menu()
    )
    return ConversationHandler.END


def main():
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render")

    if not GROUP_ID:
        logging.warning("GROUP_ID не налаштований")

    external_url = "".join(
        os.getenv("RENDER_EXTERNAL_URL", "").split()
    )

    if not external_url.startswith("https://"):
        raise RuntimeError(
            "RENDER_EXTERNAL_URL має бути HTTPS адресою"
        )

    external_url = external_url.rstrip("/")
    port = int(os.getenv("PORT", "10000"))

    webhook_path = "telegram-webhook"
    webhook_url = f"{external_url}/{webhook_path}"

    secret = hashlib.sha256(
        TOKEN.encode("utf-8")
    ).hexdigest()

    app = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    order = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(buttons, pattern="^order$")
        ],
        states={
            NAME: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_name
                )
            ],
            PHONE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_phone
                )
            ],
            PRODUCT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_product
                )
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel)
        ],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(order)
    app.add_handler(CallbackQueryHandler(buttons))

    logging.info("Запуск Sneaker Store Ukraine")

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
