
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
    ConversationHandler,
    MessageHandler,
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


# Синхронізація користувача з CRM
def sync_bot_user(user, phone=None):
    if not supabase or not user:
        return

    full_name = " ".join(
        part for part in [user.first_name, user.last_name] if part
    )

    data = {
        "telegram_id": user.id,
        "username": user.username,
        "full_name": full_name,
    }

    if phone is not None:
        data["phone"] = phone

    supabase.table("bot_users").upsert(
        data,
        on_conflict="telegram_id",
    ).execute()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message

    if user and supabase:
        try:
            sync_bot_user(user)
            logging.info("Користувача %s записано в CRM", user.id)
        except Exception:
            logging.exception("Помилка реєстрації користувача")

    await message.reply_text(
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
                "У каналі зібрані моделі з фото, цінами та розмірами. "
                "Щоб оформити замовлення, поверніться сюди та натисніть "
                "«🛍 Замовити»."
            ),
            reply_markup=keyboard,
        )

    elif q.data == "contacts":
        await context.bot.send_message(
            chat_id=q.from_user.id,
            text="☎️ Напишіть нам своє запитання.",
            reply_markup=menu(),
        )

    elif q.data == "order":
        context.user_data.clear()
        await context.bot.send_message(
            chat_id=q.from_user.id,
            text="Як вас звати?",
        )
        return NAME

    return ConversationHandler.END


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()

    if not name:
        await update.message.reply_text("Будь ласка, введіть своє ім'я:")
        return NAME

    context.user_data["name"] = name
    await update.message.reply_text("Введіть номер телефону:")
    return PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = (update.message.text or "").strip()

    if not phone:
        await update.message.reply_text("Будь ласка, введіть номер телефону:")
        return PHONE

    context.user_data["phone"] = phone

    # Оновлюємо телефон користувача в CRM
    if supabase:
        try:
            sync_bot_user(update.effective_user, phone=phone)
        except Exception:
            logging.exception("Не вдалося зберегти телефон у bot_users")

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
                "Не знайшов такого товару в каталозі CRM.\n"
                "Перевірте назву або введіть іншу:"
            )
            return PRODUCT

        keyboard = []

        for product in products:
            title = (
                f"{product['name']} — "
                f"{float(product.get('price') or 0):.2f} грн"
            )

            keyboard.append([
                InlineKeyboardButton(
                    title,
                    callback_data=f"prod:{product['id']}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "❌ Скасувати",
                callback_data="cancel_order",
            )
        ])

        await update.message.reply_text(
            "Знайшов такі товари. Оберіть потрібний:",
            reply_markup=InlineKeyboardMarkup(keyboard),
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

    if not supabase:
        await q.edit_message_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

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
            .execute()
        )

        all_sizes = sizes_result.data or []

        if all_sizes:
            available_sizes = [
                item for item in all_sizes
                if int(item.get("stock") or 0) > 0
            ]

            if not available_sizes:
                await q.edit_message_text(
                    "На жаль, усі розміри цього товару закінчилися."
                )
                return ConversationHandler.END

            keyboard = [
                [InlineKeyboardButton(
                    f"{item['size']} (залишок: {item['stock']})",
                    callback_data=f"size:{item['id']}",
                )]
                for item in available_sizes
            ]

            keyboard.append([
                InlineKeyboardButton(
                    "❌ Скасувати",
                    callback_data="cancel_order",
                )
            ])

            await q.edit_message_text(
                f"Обрано: {product['name']}\n"
                f"Ціна: {float(product.get('price') or 0):.2f} грн\n\n"
                "Оберіть розмір:",
                reply_markup=InlineKeyboardMarkup(keyboard),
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
            "Не вдалося отримати інформацію про товар. Спробуйте пізніше."
        )
        return ConversationHandler.END


async def choose_size(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if not supabase:
        await q.edit_message_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

    size_id = q.data.split(":", 1)[1]
    product = context.user_data.get("selected_product")

    if not product:
        await q.edit_message_text(
            "Почніть оформлення замовлення ще раз: /start"
        )
        return ConversationHandler.END

    try:
        result = (
            supabase.table("product_sizes")
            .select("id,product_id,size,stock")
            .eq("id", size_id)
            .eq("product_id", product["id"])
            .limit(1)
            .execute()
        )

        if not result.data:
            await q.edit_message_text("Цей розмір більше недоступний.")
            return ConversationHandler.END

        size_item = result.data[0]
        stock = int(size_item.get("stock") or 0)

        if stock <= 0:
            await q.edit_message_text("Цей розмір закінчився.")
            return ConversationHandler.END

        context.user_data["selected_size_id"] = size_id
        context.user_data["selected_size"] = size_item["size"]
        context.user_data["available_stock"] = stock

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
        quantity = int((update.message.text or "").strip())

        if quantity < 1:
            raise ValueError

    except (TypeError, ValueError):
        await update.message.reply_text(
            "Введіть ціле число, наприклад 1:"
        )
        return QUANTITY

    stock = int(context.user_data.get("available_stock") or 0)

    if quantity > stock:
        await update.message.reply_text(
            f"На складі є лише {stock} шт. Введіть меншу кількість:"
        )
        return QUANTITY

    product = context.user_data.get("selected_product")

    if not product:
        await update.message.reply_text(
            "Дані товару загубилися. Почніть замовлення ще раз: /start"
        )
        return ConversationHandler.END

    price = float(product.get("price") or 0)
    total = round(price * quantity, 2)

    context.user_data["quantity"] = quantity
    context.user_data["total"] = total

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "✅ Підтвердити замовлення",
            callback_data="confirm_order",
        )],
        [InlineKeyboardButton(
            "❌ Скасувати",
            callback_data="cancel_order",
        )],
    ])

    await update.message.reply_text(
        "Перевірте замовлення:\n\n"
        f"Товар: {product['name']}\n"
        f"Розмір: {context.user_data['selected_size']}\n"
        f"Кількість: {quantity}\n"
        f"Ціна за одиницю: {price:.2f} грн\n"
        f"Разом: {total:.2f} грн\n\n"
        "Підтверджуєте?",
        reply_markup=keyboard,
    )

    return CONFIRM


async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if not supabase:
        await q.edit_message_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

    required = (
        "name",
        "phone",
        "selected_product",
        "selected_size",
        "quantity",
    )

    if any(key not in context.user_data for key in required):
        await q.edit_message_text(
            "Дані замовлення застаріли. Почніть знову: /start"
        )
        context.user_data.clear()
        return ConversationHandler.END

    user = q.from_user
    product = context.user_data["selected_product"]
    quantity = int(context.user_data["quantity"])
    price = float(product.get("price") or 0)
    total = round(price * quantity, 2)

    try:
        rpc_result = supabase.rpc(
            "create_order_and_deduct_stock",
            {
                "p_telegram_id": user.id,
                "p_customer_name": context.user_data["name"],
                "p_phone": context.user_data["phone"],
                "p_product_id": product["id"],
                "p_size": context.user_data["selected_size"],
                "p_quantity": quantity,
                "p_price": price,
            },
        ).execute()

        rpc_rows = rpc_result.data or []

        if isinstance(rpc_rows, dict):
            rpc_rows = [rpc_rows]

        if not rpc_rows:
            raise RuntimeError(
                "CRM не повернула номер створеного замовлення"
            )

        order = rpc_rows[0]
        order_number = order.get("order_number") or "—"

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
                    ),
                )
            except Exception:
                logging.exception(
                    "Не вдалося повідомити групу про замовлення"
                )

        await context.bot.send_message(
            chat_id=user.id,
            text="Головне меню:",
            reply_markup=menu(),
        )

    except Exception as exc:
        logging.exception("Помилка створення замовлення")
        error_text = str(exc).lower()

        if "недостатньо" in error_text or "insufficient_stock" in error_text:
            message = (
                "На жаль, потрібної кількості вже немає в наявності. "
                "Оберіть іншу кількість або розмір."
            )
        elif "товар не знайдено" in error_text or "product_not_found" in error_text:
            message = "Цей товар більше недоступний. Оберіть інший товар."
        else:
            message = (
                "Не вдалося оформити замовлення. "
                "Залишок не змінено. Спробуйте пізніше."
            )

        try:
            await q.edit_message_text(message)
        except Exception:
            logging.exception("Не вдалося показати помилку")

    context.user_data.clear()
    return ConversationHandler.END


async def cancel_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    context.user_data.clear()

    await q.edit_message_text("Замовлення скасовано.")

    await context.bot.send_message(
        chat_id=q.from_user.id,
        text="Головне меню:",
        reply_markup=menu(),
    )

    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    if update.message:
        await update.message.reply_text(
            "Дію скасовано.",
            reply_markup=menu(),
        )

    return ConversationHandler.END


async def is_channel_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        await update.effective_message.reply_text(
            "У Render не задано CHANNEL_ID."
        )
        return False

    try:
        member = await context.bot.get_chat_member(
            chat_id=int(CHANNEL_ID),
            user_id=update.effective_user.id,
        )

        if member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text(
                "Команда доступна лише адміністратору магазину."
            )
            return False

        return True

    except Exception:
        logging.exception("Не вдалося перевірити адміністратора каналу")
        await update.effective_message.reply_text(
            "Не вдалося перевірити права. Переконайтеся, "
            "що бот є адміністратором каналу."
        )
        return False


async def list_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_channel_admin(update, context):
        return

    if not supabase:
        await update.effective_message.reply_text(
            "CRM тимчасово недоступна."
        )
        return

    try:
        result = (
            supabase.table("orders")
            .select(
                "id,order_number,customer_name,phone,"
                "product_name,total,created_at,status"
            )
            .eq("status", "new")
            .order("created_at", desc=True)
            .limit(10)
            .execute()
        )

        orders = result.data or []

        if not orders:
            await update.effective_message.reply_text(
                "📦 Нових замовлень поки немає."
            )
            return

        for order in orders:
            items_result = (
                supabase.table("order_items")
                .select("product_name,size,quantity,price,subtotal")
                .eq("order_id", order["id"])
                .execute()
            )

            items = items_result.data or []

            message = (
                f"🛍 ЗАМОВЛЕННЯ №{order.get('order_number', '—')}\n\n"
                f"Ім'я: {order.get('customer_name') or '—'}\n"
                f"Телефон: {order.get('phone') or '—'}\n"
                f"Товар: {order.get('product_name') or '—'}\n"
            )

            for item in items:
                message += (
                    f"\n• {item.get('product_name') or 'Товар'}"
                    f"\n  Розмір: {item.get('size') or '—'}"
                    f"\n  Кількість: {item.get('quantity') or 0}"
                    f"\n  Ціна: {item.get('price') or 0} грн\n"
                )

            message += (
                f"\nСума: {order.get('total') or 0} грн"
                f"\nСтатус: {order.get('status') or '—'}"
                f"\nДата: {order.get('created_at') or '—'}"
            )

            await update.effective_message.reply_text(message)

    except Exception:
        logging.exception("Помилка отримання замовлень")
        await update.effective_message.reply_text(
            "Не вдалося завантажити замовлення з CRM."
        )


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

    if not update.message.photo:
        await update.message.reply_text("Надішліть фото товару.")
        return POST_PHOTO

    caption = (
        f"👟 {item.get('name', '')}\n"
        f"💰 Ціна: {item.get('price', '')}\n"
        f"📏 Розміри: {item.get('sizes', '')}\n\n"
        f"{item.get('description', '')}"
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "🛍 Замовити",
            callback_data="order",
        )
    ]])

    try:
        await context.bot.send_photo(
            chat_id=int(CHANNEL_ID),
            photo=update.message.photo[-1].file_id,
            caption=caption,
            reply_markup=keyboard,
        )

        await update.message.reply_text(
            "✅ Товар успішно опубліковано в каналі!",
            reply_markup=menu(),
        )

    except Exception:
        logging.exception("Помилка публікації товару")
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
        logging.warning(
            "SUPABASE_URL або SUPABASE_SERVICE_ROLE_KEY не налаштований"
        )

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
    secret = hashlib.sha256(TOKEN.encode("utf-8")).hexdigest()

    app = Application.builder().token(TOKEN).build()

    order_conversation = ConversationHandler(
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
                CallbackQueryHandler(
                    confirm_order,
                    pattern="^confirm_order$",
                )
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(
                cancel_order,
                pattern="^cancel_order$",
            ),
        ],
    )

    publish_conversation = ConversationHandler(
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
                    post_description,
                )
            ],
            POST_PHOTO: [
                MessageHandler(filters.PHOTO, post_photo)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("orders", list_orders))
    app.add_handler(order_conversation)
    app.add_handler(publish_conversation)
    app.add_handler(CallbackQueryHandler(buttons))

    logging.info("Запуск Telegram-магазину")

    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path="telegram-webhook",
        webhook_url=webhook_url,
        secret_token=secret,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
