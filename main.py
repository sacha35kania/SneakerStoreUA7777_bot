
import asyncio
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
            keyboard.append([
                InlineKeyboardButton(
                    f"{item['name']} — {float(item.get('price') or 0):.2f} грн",
                    callback_data=f"prod:{item['id']}",
                )
            ])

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
        await update.message.reply_text(
            "Введіть ціле число, наприклад 1:"
        )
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
            try:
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
                logging.exception("Замовлення створено, але сповіщення не надіслано")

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


# ==========================================
# ПУБЛІКАЦІЯ ТОВАРІВ У TELEGRAM
# ==========================================

async def publish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not supabase:
        await update.message.reply_text("❌ Supabase не підключений.")
        return

    if not CHANNEL_ID:
        await update.message.reply_text(
            "❌ Не налаштовано CHANNEL_ID у Render."
        )
        return

    try:
        channel_id = int(CHANNEL_ID)

        member = await context.bot.get_chat_member(
            chat_id=channel_id,
            user_id=update.effective_user.id,
        )

        if member.status not in ("administrator", "creator"):
            await update.message.reply_text(
                "❌ Публікувати товари може тільки адміністратор каналу."
            )
            return

        bot_member = await context.bot.get_chat_member(
            chat_id=channel_id,
            user_id=context.bot.id,
        )

        if bot_member.status not in ("administrator", "creator"):
            await update.message.reply_text(
                "❌ Додай бота адміністраторам каналу "
                "з правом публікації повідомлень."
            )
            return

    except Exception as exc:
        logging.exception("Помилка перевірки каналу")
        await update.message.reply_text(
            f"❌ Не вдалося перевірити канал: {str(exc)[:300]}"
        )
        return

    await update.message.reply_text("⏳ Починаю публікацію товарів...")

    published = 0
    skipped = 0
    failed = 0
    sent_unmarked = 0

    try:
        result = (
            supabase.table("products")
            .select("id,name,price,stock,size,image_url,telegram_published")
            .eq("is_active", True)
            .eq("telegram_published", False)
            .limit(10)
            .execute()
        )

        products = result.data or []

        if not products:
            await update.message.reply_text(
                "Усі активні товари вже опубліковані "
                "або немає товарів для публікації."
            )
            return

    except Exception as exc:
        logging.exception("Помилка отримання товарів із Supabase")
        await update.message.reply_text(
            f"❌ Помилка читання товарів із бази: {str(exc)[:300]}"
        )
        return

    for product in products:
        product_id = product.get("id")
        product_name = product.get("name") or "Без назви"

        try:
            image_url = (product.get("image_url") or "").strip()

            if not image_url:
                logging.warning("Товар без фото: %s", product_id)
                skipped += 1
                continue

            sizes_result = (
                supabase.table("product_sizes")
                .select("size,stock")
                .eq("product_id", product_id)
                .execute()
            )

            sizes = [
                item for item in (sizes_result.data or [])
                if int(item.get("stock") or 0) > 0
            ]

            if sizes:
                sizes_text = "\n".join(
                    f"• {item['size']} — {item['stock']} шт."
                    for item in sizes
                )
            else:
                stock = int(product.get("stock") or 0)

                if stock <= 0:
                    skipped += 1
                    continue

                sizes_text = (
                    f"• {product.get('size') or 'Уточнюйте'} — {stock} шт."
                )

            price = float(product.get("price") or 0)

            caption = (
                f"👟 {product_name}\n\n"
                f"💰 Ціна: {price:.2f} грн\n\n"
                f"📏 Розміри та залишки:\n{sizes_text}\n\n"
                "💙💛 Замовляйте у нашому Telegram-боті!"
            )

            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "🛍 Замовити",
                    url="https://t.me/SneakerStoreUA7777_bot",
                )
            ]])

            sent = False

            for attempt in range(5):
                try:
                    await context.bot.send_photo(
                        chat_id=channel_id,
                        photo=image_url,
                        caption=caption,
                        reply_markup=keyboard,
                    )
                    sent = True
                    break

                except RetryAfter as exc:
                    if attempt == 4:
                        raise

                    wait_seconds = int(exc.retry_after) + 2

                    logging.warning(
                        "Telegram обмежив публікацію. Повтор через %s секунд.",
                        wait_seconds,
                    )

                    await asyncio.sleep(wait_seconds)

            if not sent:
                failed += 1
                continue

            try:
                (
                    supabase.table("products")
                    .update({"telegram_published": True})
                    .eq("id", product_id)
                    .execute()
                )
                published += 1

            except Exception:
                sent_unmarked += 1
                logging.exception(
                    "Фото опубліковано, але товар не позначено в базі: %s",
                    product_id,
                )

            await asyncio.sleep(3)

        except Exception as exc:
            failed += 1
            logging.exception(
                "Помилка товару %s (%s)",
                product_id,
                product_name,
            )
            logging.error("Деталі помилки: %s", str(exc)[:1000])
            continue

    await update.message.reply_text(
        "📊 Результат публікації:\n\n"
        f"✅ Опубліковано й позначено в базі: {published}\n"
        f"⚠️ Опубліковано, але не позначено в базі: {sent_unmarked}\n"
        f"⏭ Пропущено: {skipped}\n"
        f"❌ Помилок: {failed}"
    )


# ==========================================
# ОБРОБНИК ПОМИЛОК
# ==========================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logging.error(
        "Помилка під час обробки Telegram-запиту",
        exc_info=(
            type(context.error),
            context.error,
            context.error.__traceback__,
        ) if context.error else None,
    )


# ==========================================
# ЗАПУСК TELEGRAM-БОТА
# ==========================================

def main():
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render.")

    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError(
            "Не задано SUPABASE_URL або SUPABASE_SERVICE_ROLE_KEY."
        )

    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    port = int(os.getenv("PORT", "10000"))

    if not render_url:
        raise RuntimeError("Не задано RENDER_EXTERNAL_URL у Render.")

    application = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    application.add_handler(CommandHandler("start", start))

    order_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(begin_order, pattern="^order$")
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
                CallbackQueryHandler(choose_product, pattern="^prod:")
            ],
            CHOOSE_SIZE: [
                CallbackQueryHandler(choose_size, pattern="^size:")
            ],
            QUANTITY: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_quantity,
                )
            ],
            CONFIRM: [
                CallbackQueryHandler(
                    confirm_order,
                    pattern="^confirm_order$",
                )
            ],
        },
        fallbacks=[
            CallbackQueryHandler(
                cancel_order,
                pattern="^cancel_order$",
            ),
            CommandHandler("cancel", cancel),
        ],
        allow_reentry=True,
    )

    application.add_handler(order_handler)

    application.add_handler(
        CallbackQueryHandler(
            buttons,
            pattern="^(catalog|contacts)$",
        )
    )

    application.add_handler(CommandHandler("publish", publish))

    application.add_error_handler(error_handler)

    logging.info("Запуск Telegram-бота через webhook...")

    application.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path=TOKEN,
        webhook_url=f"{render_url}/{TOKEN}",
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()
