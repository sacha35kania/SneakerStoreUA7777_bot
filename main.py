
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

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_CHAT_ID")

NAME, PHONE, PRODUCT = range(3)


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👟 Каталог", callback_data="catalog")],
        [InlineKeyboardButton("🛍 Замовити", callback_data="order")],
        [InlineKeyboardButton("☎️ Контакти", callback_data="contacts")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Вітаємо у Sneaker Store Ukraine! 💙💛\nОберіть дію:",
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
    context.user_data["name"] = update.message.text
    await update.message.reply_text("Введіть номер телефону:")
    return PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["phone"] = update.message.text
    await update.message.reply_text("Яке взуття бажаєте замовити?")
    return PRODUCT


async def get_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID:
        await update.message.reply_text(
            "Дякуємо! Заявку отримано, але адміністратор ще не налаштований."
        )
    else:
        text = (
            "🛍 НОВЕ ЗАМОВЛЕННЯ\n\n"
            f"Ім'я: {context.user_data['name']}\n"
            f"Телефон: {context.user_data['phone']}\n"
            f"Товар: {update.message.text}"
        )
        await context.bot.send_message(
            chat_id=int(ADMIN_ID),
            text=text
        )
        await update.message.reply_text("Дякуємо! Заявку передано магазину 💙💛")

    context.user_data.clear()
    await update.message.reply_text("Головне меню:", reply_markup=menu())
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Замовлення скасовано.", reply_markup=menu())
    return ConversationHandler.END


def main():
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render Environment")

    app = Application.builder().token(TOKEN).build()

    order = ConversationHandler(
        entry_points=[CallbackQueryHandler(buttons, pattern="^order$")],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            PRODUCT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_product)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(order)
    app.add_handler(CallbackQueryHandler(buttons))
    app.run_polling()


if __name__ == "__main__":
    main()
