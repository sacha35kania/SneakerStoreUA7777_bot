
import hashlib
import logging
import os

from supabase import create_client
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

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()

supabase = (
    create_client(SUPABASE_URL, SUPABASE_KEY)
    if SUPABASE_URL and SUPABASE_KEY
    else None
)

CATALOG_LINK = "https://t.me/+q-cn7EyIfmpkNGZi"

NAME, PHONE, PRODUCT, CHOOSE_PRODUCT, CHOOSE_SIZE, QUANTITY, CONFIRM = range(7)
POST_NAME, POST_PRICE, POST_SIZES, POST_DESCRIPTION, POST_PHOTO = range(7, 12)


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
                "Оберіть товар і натисніть «🛍 Замовити»."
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
        context.user_data.clear()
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
    await update.message.reply_text(
        "Введіть назву товару, який бажаєте замовити:"
    )
    return PRODUCT


async def get_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not supabase:
        await update.message.reply_text(
            "CRM тимчасово недоступна. Спробуйте пізніше."
        )
        return ConversationHandler.END

    search_text = update.message.text.strip()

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
                "Не знайшов такого товару в каталозі CRM.\n"
                "Перевірте назву або введіть іншу:"
            )
            return PRODUCT

        context.user_data["found_products"] = products

        keyboard = []
        for product in products:
            title = (
                f"{product['name']} — "
                f"{float(product.get('price') or 0):.2f} грн"
            )
            keyboard.append([InlineKeyboardButton(
                title,
                callback_data=f"prod:{product['id']}"
            )])

        keyboard.append([InlineKeyboardButton(
            "❌ Скасувати",
            callback_data="cancel_order"
        )])

        await update.message.reply_text(
            "Знайшов такі товари. Оберіть потрібний:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CHOOSE_PRODUCT

    except Exception:
        logging.exception("Помилка пошуку товару")
        await update.message.reply_text(
            "Помилка пошуку товару. Спробуйте ще раз."
        )
        return PRODUCT


async def choose_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    product_id = q.data.split(":", 1)[1]

    try:
        result = (
            supabase.table("products")
            .select("id,name,price,stock,size,image_url")
            .eq("id", product_id)
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not result.data:
            await q.edit_message_text("Товар більше недоступний.")
            return ConversationHandler.END

        product = result.data[0]
        context.user_data["selected_product"] = product

        sizes_result = (
            supabase.table("product_sizes")
            .select("id,size,stock")
            .eq("product_id", product_id)
            .gt("stock", 0)
            .execute()
        )

        sizes = sizes_result.data or []

        if sizes:
            keyboard = [
                [InlineKeyboardButton(
                    f"{item['size']} (залишок: {item['stock']})",
                    callback_data=f"size:{item['id']}"
                )]
                for item in sizes
            ]
            keyboard.append([InlineKeyboardButton(
                "❌ Скасувати",
                callback_data="cancel_order"
            )])

            await q.edit_message_text(
                f"Обрано: {product['name']}\n"
                f"Ціна: {float(product.get('price') or 0):.2f} грн\n\n"
                "Оберіть розмір:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return CHOOSE_SIZE

        stock = int(product.get("stock") or 0)

        if stock <= 0:
            await q.edit_message_text(
                "На жаль, цього товару зараз немає в наявності."
            )
            return ConversationHandler.END

        context.user_data["selected_size_id"] = None
        context.user_data["selected_size"] = product.get("size") or "Без розміру"
        context.user_data["available_stock"] = stock

        await q.edit_message_text(
            f"Обрано: {product['name']}\n"
            f"Розмір: {context.user_data['selected_size']}\n"
            f"Залишок: {stock}\n\n"
            "Введіть кількість:"
        )
        return QUANTITY

    except Exception:
        logging.exception("Помилка вибору товару")
        await q.edit_message_text(
            "Не вдалося отримати інформацію про товар."
        )
        return ConversationHandler.END


async def choose_size(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    size_id = q.data.split(":", 1)[1]

    try:
        result = (
            supabase.table("product_sizes")
            .select("id,size,stock")
            .eq("id", size_id)
            .limit(1)
            .execute()
        )

        if not result.data:
            await q.edit_message_text("Цей розмір більше недоступний.")
            return ConversationHandler.END

        size_item = result.data[0]
        stock = int(size_item["stock"])

        if stock <= 0:
            await q.edit_message_text("Цей розмір закінчився.")
            return ConversationHandler.END

        context.user_data["selected_size_id"] = size_id
        context.user_data["selected_size"] = size_item["size"]
        context.user_data["available_stock"] = stock

        product = context.user_data["selected_product"]

        await q.edit_message_text(
            f"Товар: {product['name']}\n"
            f"Розмір: {size_item['size']}\n"
            f"Залишок: {stock}\n\n"
            "Введіть кількість:"
        )
        return QUANTITY

    except Exception:
        logging.exception("Помилка вибору розміру")
        await q.edit_message_text("Не вдалося перевірити розмір.")
        return ConversationHandler.END


async def get_quantity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        quantity = int(update.message.text.strip())
        if quantity < 1:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Введіть ціле число, наприклад 1:")
        return QUANTITY

    stock = int(context.user_data.get("available_stock", 0))

    if quantity > stock:
        await update.message.reply_text(
            f"На складі є лише {stock} шт. Введіть меншу кількість:"
        )
        return QUANTITY

    product = context.user_data["selected_product"]
    price = float(product.get("price") or 0)
    total = round(price * quantity, 2)

    context.user_data["quantity"] = quantity
    context.user_data["total"] = total

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Підтвердити замовлення", callback_data="confirm_order")],
        [InlineKeyboardButton("❌ Скасувати", callback_data="cancel_order")],
    ])

    await update.message.reply_text(
        "Перевірте замовлення:\n\n"
        f"Товар: {product['name']}\n"
        f"Розмір: {context.user_data['selected_size']}\n"
        f"Кількість: {quantity}\n"
        f"Ціна за одиницю: {price:.2f} грн\n"
        f"Разом: {total:.2f} грн\n\n"
        "Підтверджуєте?",
        reply_markup=keyboard
    )
    return CONFIRM


async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if not supabase:
        await q.edit_message_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

    user = q.from_user
    product = context.user_data["selected_product"]
    quantity = int(context.user_data["quantity"])
    price = float(product.get("price") or 0)
    total = round(price * quantity, 2)

    try:
        customer_result = (
            supabase.table("customers")
            .upsert({
                "telegram_id": user.id,
                "name": context.user_data["name"],
                "full_name": context.user_data["name"],
                "phone": context.user_data["phone"],
            }, on_conflict="telegram_id")
            .select("id")
            .execute()
        )

        customer_id = customer_result.data[0]["id"]

        order_result = (
            supabase.table("orders")
            .insert({
                "customer_id": customer_id,
                "status": "new",
                "total": total,
                "customer_name": context.user_data["name"],
                "phone": context.user_data["phone"],
                "product_name": product["name"],
                "source": "telegram",
            })
            .select("id,order_number")
            .execute()
        )

        order = order_result.data[0]

        try:
            supabase.table("order_items").insert({
                "order_id": order["id"],
                "product_id": product["id"],
                "product_name": product["name"],
                "size": context.user_data["selected_size"],
                "quantity": quantity,
                "price": price,
                "subtotal": total,
            }).execute()
        except Exception:
            supabase.table("orders").delete().eq("id", order["id"]).execute()
            raise

        order_number = order.get("order_number", "—")

        await q.edit_message_text(
            "✅ Замовлення успішно оформлено!\n\n"
            f"Номер замовлення: {order_number}\n"
            f"Товар: {product['name']}\n"
            f"Розмір: {context.user_data['selected_size']}\n"
            f"Кількість: {quantity}\n"
            f"Сума: {total:.2f} грн\n\n"
            "Наш менеджер зв'яжеться з вами 💙💛"
        )

        if ORDER_CHAT_ID:
            try:
                await context.bot.send_message(
                    chat_id=int(ORDER_CHAT_ID),
                    text=(
                        "🛍 НОВЕ ЗАМОВЛЕННЯ З CRM\n\n"
                        f"Номер: {order_number}\n"
                        f"Ім'я: {context.user_data['name']}\n"
                        f"Телефон: {context.user_data['phone']}\n"
                        f"Товар: {product['name']}\n"
                        f"Розмір: {context.user_data['selected_size']}\n"
                        f"Кількість: {quantity}\n"
                        f"Сума: {total:.2f} грн\n"
                        f"Telegram ID: {user.id}"
                    )
                )
            except Exception:
                logging.exception("Не вдалося повідомити групу про замовлення")

    except Exception:
        logging.exception("Помилка збереження замовлення в Supabase")
        await q.edit_message_text(
            "Не вдалося зберегти замовлення. "
            "Будь ласка, спробуйте пізніше."
        )

    context.user_data.clear()
    return ConversationHandler.END


async def cancel_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    context.user_data.clear()
    await q.edit_message_text("Замовлення скасовано.")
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

    if not supabase:
        logging.warning("SUPABASE_URL або SUPABASE_SERVICE_ROLE_KEY не налаштований")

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
            CHOOSE_PRODUCT: [
                CallbackQueryHandler(choose_product, pattern=r"^prod:")
            ],
            CHOOSE_SIZE: [
                CallbackQueryHandler(choose_size, pattern=r"^size:")
            ],
            QUANTITY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_quantity)
            ],
            CONFIRM: [
                CallbackQueryHandler(confirm_order, pattern="^confirm_order$")
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(cancel_order, pattern="^cancel_order$"),
        ],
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
                MessageHandler(filters.TEXT & ~filters.COMMAND, post_description)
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
