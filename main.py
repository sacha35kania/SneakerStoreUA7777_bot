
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
            InlineKeyboardButton("❌ Скасувати", callback_data="cancel_order")
        ])

        await update.message.reply_text(
            "Оберіть товар:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return CHOOSE_PRODUCT

    except Exception:
        logging.exception("Помилка пошуку товару")
        await update.message.reply_text("Помилка пошуку. Спробуйте ще раз.")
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
            .execute()
        )

        sizes = sizes_result.data or []
        available = [
            item for item in sizes
            if int(item.get("stock") or 0) > 0
        ]

        if available:
            keyboard = [
                [InlineKeyboardButton(
                    f"{item['size']} (залишок: {item['stock']})",
                    callback_data=f"size:{item['id']}",
                )]
                for item in available
            ]

            keyboard.append([
                InlineKeyboardButton(
                    "❌ Скасувати",
                    callback_data="cancel_order",
                )
            ])

            await q.edit_message_text(
                f"{product['name']}\n"
                f"Ціна: {float(product.get('price') or 0):.2f} грн\n\n"
                "Оберіть розмір:",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
            return CHOOSE_SIZE

        stock = int(product.get("stock") or 0)

        if stock <= 0:
            await q.edit_message_text("Товару немає в наявності.")
            return ConversationHandler.END

        context.user_data["selected_size_id"] = None
        context.user_data["selected_size"] = product.get("size") or "Уточнюйте"
        context.user_data["available_stock"] = stock

        await q.edit_message_text(
            f"Розмір: {context.user_data['selected_size']}\n"
            f"Залишок: {stock}\n\n"
            "Введіть кількість:"
        )
        return QUANTITY

    except Exception:
        logging.exception("Помилка вибору товару")
        await q.edit_message_text("Не вдалося отримати товар.")
        return ConversationHandler.END


async def choose_size(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    size_id = q.data.split(":", 1)[1]
    product = context.user_data.get("selected_product")

    if not product:
        await q.edit_message_text("Почніть замовлення знову: /start")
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
            await q.edit_message_text("Розмір недоступний.")
            return ConversationHandler.END

        item = result.data[0]
        stock = int(item.get("stock") or 0)

        if stock <= 0:
            await q.edit_message_text("Цей розмір закінчився.")
            return ConversationHandler.END

        context.user_data["selected_size_id"] = size_id
        context.user_data["selected_size"] = item["size"]
        context.user_data["available_stock"] = stock

        await q.edit_message_text(
            f"Товар: {product['name']}\n"
            f"Розмір: {item['size']}\n"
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
    except ValueError:
        await update.message.reply_text("Введіть ціле число, наприклад 1:")
        return QUANTITY

    stock = int(context.user_data.get("available_stock") or 0)

    if quantity > stock:
        await update.message.reply_text(
            f"Є лише {stock} шт. Введіть меншу кількість:"
        )
        return QUANTITY

    product = context.user_data.get("selected_product")

    if not product:
        await update.message.reply_text("Почніть замовлення знову: /start")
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

    product = context.user_data.get("selected_product")

    if not product:
        await q.edit_message_text("Почніть замовлення знову: /start")
        context.user_data.clear()
        return ConversationHandler.END

    try:
        quantity = int(context.user_data["quantity"])
        price = float(product.get("price") or 0)

        result = supabase.rpc(
            "create_order_and_deduct_stock",
            {
                "p_telegram_id": q.from_user.id,
                "p_customer_name": context.user_data["name"],
                "p_phone": context.user_data["phone"],
                "p_product_id": product["id"],
                "p_size": context.user_data["selected_size"],
                "p_quantity": quantity,
                "p_price": price,
            },
        ).execute()

        rows = result.data or []
        if isinstance(rows, dict):
            rows = [rows]

        if not rows:
            raise RuntimeError("CRM не повернула номер замовлення")

        order_number = rows[0].get("order_number") or "—"
        total = round(price * quantity, 2)

        await q.edit_message_text(
            "✅ Замовлення успішно оформлено!\n\n"
            f"Номер: {order_number}\n"
            f"Товар: {product['name']}\n"
            f"Розмір: {context.user_data['selected_size']}\n"
            f"Кількість: {quantity}\n"
            f"Сума: {total:.2f} грн\n\n"
            "Наш менеджер зв'яжеться з вами 💙💛"
        )

        if ORDER_CHAT_ID:
            await context.bot.send_message(
                chat_id=int(ORDER_CHAT_ID),
                text=(
                    "🛍 НОВЕ ЗАМОВЛЕННЯ\n\n"
                    f"Номер: {order_number}\n"
                    f"Ім'я: {context.user_data['name']}\n"
                    f"Телефон: {context.user_data['phone']}\n"
                    f"Товар: {product['name']}\n"
                    f"Розмір: {context.user_data['selected_size']}\n"
                    f"Кількість: {quantity}\n"
                    f"Сума: {total:.2f} грн\n"
                    f"Telegram ID: {q.from_user.id}"
                ),
            )

    except Exception:
        logging.exception("Помилка оформлення замовлення")
        await q.edit_message_text(
            "❌ Не вдалося оформити замовлення. "
            "Спробуйте пізніше або зверніться до менеджера."
        )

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
        await update.message.reply_text("У Render не задано CHANNEL_ID.")
        return False

    try:
        member = await context.bot.get_chat_member(
            chat_id=int(CHANNEL_ID),
            user_id=update.effective_user.id,
        )

        if member.status not in ("administrator", "creator"):
            await update.message.reply_text(
                "Команда доступна лише адміністратору каналу."
            )
            return False

        return True

    except Exception:
        logging.exception("Помилка перевірки адміністратора")
        await update.message.reply_text(
            "Перевірте, чи бот є адміністратором каналу."
        )
        return False


async def publish_catalog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_channel_admin(update, context):
        return

    if not supabase:
        await update.message.reply_text("CRM тимчасово недоступна.")
        return

    await update.message.reply_text("🔄 Завантажую товари з каталогу...")

    published = 0
    failed = 0

    try:
        result = (
            supabase.table("products")
            .select("id,name,price,stock,size,image_url,description")
            .eq("is_active", True)
            .eq("telegram_published", False)
            .gt("stock", 0)
            .order("created_at")
            .limit(100)
            .execute()
        )

        products = [
            item for item in (result.data or [])
            if item.get("image_url")
        ][:10]

        if not products:
            await update.message.reply_text(
                "Немає нових товарів для публікації."
            )
            return

        for product in products:
            try:
                sizes_result = (
                    supabase.table("product_sizes")
                    .select("size,stock")
                    .eq("product_id", product["id"])
                    .execute()
                )

                sizes = [
                    f"{item['size']} (залишок: {item['stock']})"
                    for item in (sizes_result.data or [])
                    if int(item.get("stock") or 0) > 0
                ]

                if not sizes and int(product.get("stock") or 0) > 0:
                    sizes = [
                        f"{product.get('size') or 'Уточнюйте'} "
                        f"(залишок: {product['stock']})"
                    ]

                price = float(product.get("price") or 0)

                caption = (
                    f"👟 {product.get('name') or 'Взуття'}\n\n"
                    f"💰 Ціна: {price:.2f} грн\n"
                    f"📏 Розміри:\n"
                    + (
                        "\n".join(sizes)
                        if sizes else "Уточнюйте наявність"
                    )
                    + "\n\n💙💛 Магазин взуття на твої ніжки"
                )

                if len(caption) > 1024:
                    caption = caption[:1020] + "..."

                keyboard = InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        "🛍 Замовити",
                        callback_data="order",
                    )
                ]])

                await context.bot.send_photo(
                    chat_id=int(CHANNEL_ID),
                    photo=product["image_url"],
                    caption=caption,
                    reply_markup=keyboard,
                )

                supabase.table("products").update(
                    {"telegram_published": True}
                ).eq("id", product["id"]).execute()

                published += 1

            except Exception:
                failed += 1
                logging.exception(
                    "Не вдалося опублікувати товар %s",
                    product.get("id"),
                )

        await update.message.reply_text(
            f"✅ Опубліковано товарів: {published}\n"
            f"❌ Помилок: {failed}\n\n"
            "Для наступних товарів запусти /publish ще раз."
        )

    except Exception:
        logging.exception("Помилка завантаження каталогу")
        await update.message.reply_text(
            "❌ Помилка завантаження каталогу. Перевір журнали Render."
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render")

    if not CHANNEL_ID:
        logging.warning("CHANNEL_ID не налаштований")

    if not ORDER_CHAT_ID:
        logging.warning("GROUP_ID або ADMIN_CHAT_ID не налаштований")

    if not supabase:
        logging.warning("Supabase не налаштований")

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

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("publish", publish_catalog))
    app.add_handler(order)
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
