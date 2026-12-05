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

# -------------------- НАЛАШТУВАННЯ --------------------

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = "".join(os.getenv("BOT_TOKEN", "").split())
CHANNEL_ID = os.getenv("CHANNEL_ID", "@httpstmemagazyn_vzuttya_ua").strip()

# Підтримує GROUP_ID, ADMIN_CHAT_ID та ADMIN_ID.
ORDER_CHAT_ID = (
    os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    or os.getenv("GROUP_ID", "").strip()
    or os.getenv("TELEGRAM_GROUP_ID", "").strip()
    or os.getenv("ADMIN_CHAT_ID", "").strip()
    or os.getenv("ADMIN_ID", "").strip()
)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()

BOT_USERNAME = "SneakerStoreUA7777_bot"

# Основне посилання на публічний канал магазину.
# За потреби його можна перевизначити змінною CATALOG_LINK у Render.
CATALOG_LINK = os.getenv(
    "CATALOG_LINK",
    "https://magazyn-vzuttya.onrender.com",
).strip()

supabase = (
    create_client(SUPABASE_URL, SUPABASE_KEY)
    if SUPABASE_URL and SUPABASE_KEY
    else None
)

NAME, PHONE, PRODUCT, CHOOSE_PRODUCT, CHOOSE_SIZE, QUANTITY, CONFIRM = range(7)


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👟 Каталог", callback_data="catalog")],
        [InlineKeyboardButton("🛍 Замовити", callback_data="order")],
        [InlineKeyboardButton("☎️ Контакти", callback_data="contacts")],
    ])


def catalog_keyboard():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("👟 Відкрити каталог товарів", url=CATALOG_LINK)
    ]])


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
            data, on_conflict="telegram_id"
        ).execute()
    except Exception:
        logging.exception("Помилка збереження користувача в bot_users")


def load_product(product_id):
    result = (
        supabase.table("products")
        .select("id,name,price,stock,size,image_url")
        .eq("id", product_id)
        .eq("is_active", True)
        .limit(1)
        .execute()
    )
    return (result.data or [None])[0]


def get_chat_target(value):
    """Telegram приймає числовий chat_id або @username."""
    if not value:
        return None
    value = str(value).strip()
    try:
        return int(value)
    except ValueError:
        return value


# -------------------- КОМАНДИ ДЛЯ ПЕРЕВІРКИ --------------------

async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    await update.effective_message.reply_text(
        f"Ваш Telegram ID: {user_id}\n"
        f"ID цього чату: {chat_id}"
    )


async def catalog_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "👟 Наш каталог взуття 💙💛\n\n"
        "Перегляньте моделі, фото, ціни та розміри в каналі магазину.",
        reply_markup=catalog_keyboard(),
    )


# -------------------- START / ЗАМОВЛЕННЯ З КАНАЛУ --------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    sync_bot_user(update.effective_user)

    args = context.args or []

    if args and args[0].startswith("order_"):
        product_id = args[0][6:]

        if not supabase:
            await update.effective_message.reply_text(
                "CRM тимчасово недоступна. Спробуйте пізніше."
            )
            return ConversationHandler.END

        try:
            product = load_product(product_id)
            if not product:
                await update.effective_message.reply_text(
                    "Цей товар більше недоступний.",
                    reply_markup=menu(),
                )
                return ConversationHandler.END

            context.user_data["selected_product"] = product
            await update.effective_message.reply_text(
                f"👟 Ви обрали: {product['name']}\n"
                f"💰 Ціна: {float(product.get('price') or 0):.2f} грн\n\n"
                "Для оформлення замовлення введіть своє ім'я:"
            )
            return NAME

        except Exception:
            logging.exception("Помилка відкриття товару з посилання")
            await update.effective_message.reply_text(
                "Не вдалося відкрити товар. Спробуйте пізніше.",
                reply_markup=menu(),
            )
            return ConversationHandler.END

    await update.effective_message.reply_text(
        "Вітаємо у магазині «Магазин Взуття На Твої Ніжки»! 💙💛💯\n"
        "Оберіть дію:",
        reply_markup=menu(),
    )
    return ConversationHandler.END


# -------------------- КНОПКИ ГОЛОВНОГО МЕНЮ --------------------

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "catalog":
        await context.bot.send_message(
            chat_id=query.from_user.id,
            text=(
                "👟 Наш каталог взуття 💙💛\n\n"
                "Тут зібрані моделі з фото, цінами та розмірами.\n"
                "Оберіть товар у каналі та натисніть «🛍 Замовити»."
            ),
            reply_markup=catalog_keyboard(),
        )

    elif query.data == "contacts":
        await context.bot.send_message(
            chat_id=query.from_user.id,
            text=(
                "☎️ Напишіть нам своє запитання у відповідь на це повідомлення. "
                "Менеджер зв'яжеться з вами."
            ),
            reply_markup=menu(),
        )


# -------------------- ПОЧАТОК ЗАМОВЛЕННЯ З МЕНЮ --------------------

async def begin_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.clear()
    await query.message.reply_text("Як до вас звертатися? Введіть ім'я:")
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

    product = context.user_data.get("selected_product")
    if product:
        return await show_product_sizes(update.message, context, product)

    await update.message.reply_text(
        "Введіть назву взуття, яке бажаєте замовити:"
    )
    return PRODUCT


# -------------------- РОЗМІРИ ТОВАРУ --------------------

async def show_product_sizes(message, context, product):
    try:
        result = (
            supabase.table("product_sizes")
            .select("id,size,stock,price")
            .eq("product_id", product["id"])
            .execute()
        )

        sizes = result.data or []
        available_sizes = [
            item for item in sizes if int(item.get("stock") or 0) > 0
        ]

        if available_sizes:
            keyboard = [
                [InlineKeyboardButton(
                    f"{item['size']} (залишок: {item['stock']})",
                    callback_data=f"size:{item['id']}",
                )]
                for item in available_sizes
            ]
            keyboard.append([
                InlineKeyboardButton("❌ Скасувати", callback_data="cancel_order")
            ])

            await message.reply_text(
                f"👟 {product['name']}\n"
                f"💰 Ціна: {float(product.get('price') or 0):.2f} грн\n\n"
                "📏 Оберіть потрібний розмір:",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
            return CHOOSE_SIZE

        stock = int(product.get("stock") or 0)
        if stock <= 0:
            await message.reply_text(
                "На жаль, товару немає в наявності.",
                reply_markup=menu(),
            )
            context.user_data.clear()
            return ConversationHandler.END

        context.user_data["selected_size_id"] = None
        context.user_data["selected_size"] = product.get("size") or "Уточнюйте"
        context.user_data["available_stock"] = stock

        await message.reply_text(
            f"Розмір: {context.user_data['selected_size']}\n"
            f"Залишок: {stock} шт.\n\n"
            "Введіть кількість:"
        )
        return QUANTITY

    except Exception:
        logging.exception("Помилка отримання розмірів товару")
        await message.reply_text(
            "Не вдалося отримати розміри товару. Спробуйте пізніше."
        )
        return ConversationHandler.END


# -------------------- ПОШУК ТОВАРУ --------------------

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
    query = update.callback_query
    await query.answer()

    if not supabase:
        await query.edit_message_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

    product_id = query.data.split(":", 1)[1]
    try:
        product = load_product(product_id)
        if not product:
            await query.edit_message_text("Товар більше недоступний.")
            return ConversationHandler.END

        context.user_data["selected_product"] = product
        return await show_product_sizes(query.message, context, product)

    except Exception:
        logging.exception("Помилка вибору товару")
        await query.edit_message_text("Не вдалося отримати товар.")
        return ConversationHandler.END


# -------------------- ВИБІР РОЗМІРУ --------------------

async def choose_size(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    product = context.user_data.get("selected_product")
    if not product:
        await query.edit_message_text("Почніть замовлення знову: /start")
        return ConversationHandler.END

    size_id = query.data.split(":", 1)[1]
    try:
        result = (
            supabase.table("product_sizes")
            .select("id,product_id,size,stock,price")
            .eq("id", size_id)
            .eq("product_id", product["id"])
            .limit(1)
            .execute()
        )

        if not result.data:
            await query.edit_message_text("Розмір недоступний.")
            return ConversationHandler.END

        item = result.data[0]
        stock = int(item.get("stock") or 0)
        if stock <= 0:
            await query.edit_message_text("Цей розмір закінчився.")
            return ConversationHandler.END

        context.user_data["selected_size_id"] = size_id
        context.user_data["selected_size"] = item["size"]
        context.user_data["selected_size_price"] = float(item.get("price") if item.get("price") is not None else product.get("price") or 0)
        context.user_data["available_stock"] = stock

        await query.edit_message_text(
            f"Товар: {product['name']}\n"
            f"Розмір: {item['size']}\n"
            f"Залишок: {stock}\n\n"
            "Введіть кількість:"
        )
        return QUANTITY

    except Exception:
        logging.exception("Помилка вибору розміру")
        await query.edit_message_text("Не вдалося перевірити розмір.")
        return ConversationHandler.END


# -------------------- КІЛЬКІСТЬ І ПІДТВЕРДЖЕННЯ --------------------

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

    price = float(context.user_data.get("selected_size_price", product.get("price") or 0))
    total = round(price * quantity, 2)
    context.user_data["quantity"] = quantity
    context.user_data["total"] = total

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "✅ Підтвердити замовлення", callback_data="confirm_order"
        )],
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
        reply_markup=keyboard,
    )
    return CONFIRM


async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not supabase:
        await query.edit_message_text("CRM тимчасово недоступна.")
        return ConversationHandler.END

    product = context.user_data.get("selected_product")
    if not product:
        await query.edit_message_text("Почніть замовлення знову: /start")
        context.user_data.clear()
        return ConversationHandler.END

    try:
        quantity = int(context.user_data["quantity"])
        price = float(context.user_data.get("selected_size_price", product.get("price") or 0))

        result = supabase.rpc(
            "create_order_and_deduct_stock",
            {
                "p_telegram_id": query.from_user.id,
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
        if not rows or not isinstance(rows[0], dict):
            raise RuntimeError(
                "CRM не повернула номер замовлення. Перевірте RPC-функцію."
            )

        order_number = rows[0].get("order_number") or "—"
        total = round(price * quantity, 2)

        admin_notified = False
        if ORDER_CHAT_ID:
            try:
                target = get_chat_target(ORDER_CHAT_ID)
                await context.bot.send_message(
                    chat_id=target,
                    text=(
                        "🛍 НОВЕ ЗАМОВЛЕННЯ\n\n"
                        f"Номер: {order_number}\n"
                        f"Ім'я: {context.user_data['name']}\n"
                        f"Телефон: {context.user_data['phone']}\n"
                        f"Товар: {product['name']}\n"
                        f"Розмір: {context.user_data['selected_size']}\n"
                        f"Кількість: {quantity}\n"
                        f"Сума: {total:.2f} грн\n"
                        f"Telegram ID: {query.from_user.id}"
                    ),
                )
                admin_notified = True
            except Exception:
                logging.exception("Замовлення збережено, але сповіщення не надіслано")
        else:
            logging.warning(
                "ORDER_CHAT_ID не налаштований: замовлення %s не надіслано адміністратору",
                order_number,
            )

        confirmation = (
            "✅ Замовлення успішно оформлено!\n\n"
            f"Номер: {order_number}\n"
            f"Товар: {product['name']}\n"
            f"Розмір: {context.user_data['selected_size']}\n"
            f"Кількість: {quantity}\n"
            f"Сума: {total:.2f} грн\n\n"
        )

        if admin_notified:
            confirmation += "Наш менеджер отримав замовлення та зв'яжеться з вами 💙💛"
        else:
            confirmation += (
                "Замовлення збережено. Менеджер перевірить його та зв'яжеться "
                "з вами. Якщо потрібно терміново — напишіть у канал магазину."
            )

        await query.edit_message_text(confirmation)

    except Exception as exc:
        logging.exception("Помилка оформлення замовлення")
        error_text = str(exc).lower()
        if "size_unavailable" in error_text:
            message = "❌ Обраний розмір уже недоступний. Почніть замовлення знову та оберіть інший розмір."
        elif "insufficient_stock" in error_text:
            message = "❌ На жаль, потрібної кількості вже немає в наявності. Оновіть каталог і спробуйте ще раз."
        elif "product_not_found" in error_text:
            message = "❌ Цей товар більше недоступний. Оберіть інший товар у каталозі."
        else:
            message = "❌ Не вдалося оформити замовлення. Спробуйте пізніше або зверніться до менеджера."
        await query.edit_message_text(message)

    context.user_data.clear()
    return ConversationHandler.END


# -------------------- СКАСУВАННЯ --------------------

async def cancel_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.clear()

    await query.edit_message_text("Замовлення скасовано.")
    await context.bot.send_message(
        chat_id=query.from_user.id,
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


# -------------------- ПУБЛІКАЦІЯ ТОВАРІВ У КАНАЛ --------------------

async def publish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not supabase:
        await update.effective_message.reply_text("❌ Supabase не підключений.")
        return

    if not CHANNEL_ID:
        await update.effective_message.reply_text(
            "❌ Не налаштовано CHANNEL_ID у Render."
        )
        return

    channel_target = get_chat_target(CHANNEL_ID)

    try:
        member = await context.bot.get_chat_member(
            chat_id=channel_target,
            user_id=update.effective_user.id,
        )
        if member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text(
                "❌ Публікувати товари може тільки адміністратор каналу."
            )
            return

        bot_member = await context.bot.get_chat_member(
            chat_id=channel_target,
            user_id=context.bot.id,
        )
        if bot_member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text(
                "❌ Додайте бота адміністраторам каналу з правом публікації."
            )
            return

    except Exception as exc:
        logging.exception("Помилка перевірки каналу")
        await update.effective_message.reply_text(
            f"❌ Не вдалося перевірити канал: {str(exc)[:250]}"
        )
        return

    await update.effective_message.reply_text("⏳ Починаю публікацію товарів...")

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
            await update.effective_message.reply_text(
                "Немає активних товарів для публікації."
            )
            return

    except Exception as exc:
        logging.exception("Помилка отримання товарів")
        await update.effective_message.reply_text(
            f"❌ Помилка читання товарів: {str(exc)[:250]}"
        )
        return

    for product in products:
        product_id = product.get("id")
        product_name = product.get("name") or "Без назви"

        try:
            image_url = (product.get("image_url") or "").strip()
            if not image_url:
                skipped += 1
                continue

            sizes_result = (
                supabase.table("product_sizes")
                .select("size,stock")
                .eq("product_id", product_id)
                .execute()
            )
            available_sizes = [
                item for item in (sizes_result.data or [])
                if int(item.get("stock") or 0) > 0
            ]

            if available_sizes:
                sizes_text = "\n".join(
                    f"• {item['size']} — {item['stock']} шт."
                    for item in available_sizes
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
                "💙💛 Натискайте кнопку нижче, щоб замовити!"
            )

            order_link = (
                f"https://t.me/{BOT_USERNAME}?start=order_{product_id}"
            )
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("🛍 Замовити", url=order_link)
            ]])

            sent = False
            for attempt in range(5):
                try:
                    await context.bot.send_photo(
                        chat_id=channel_target,
                        photo=image_url,
                        caption=caption,
                        reply_markup=keyboard,
                    )
                    sent = True
                    break
                except RetryAfter as exc:
                    if attempt == 4:
                        raise
                    await asyncio.sleep(int(exc.retry_after) + 2)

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
                    "Товар опубліковано, але не позначено в базі: %s",
                    product_id,
                )

            await asyncio.sleep(3)

        except Exception:
            failed += 1
            logging.exception(
                "Помилка публікації товару %s (%s)",
                product_id,
                product_name,
            )

    await update.effective_message.reply_text(
        "📊 Результат публікації:\n\n"
        f"✅ Опубліковано й позначено в базі: {published}\n"
        f"⚠️ Опубліковано, але не позначено: {sent_unmarked}\n"
        f"⏭ Пропущено: {skipped}\n"
        f"❌ Помилок: {failed}"
    )


# -------------------- ОБРОБНИК ПОМИЛОК --------------------

async def error_handler(update, context):
    logging.error(
        "Помилка під час обробки Telegram-запиту",
        exc_info=(
            type(context.error),
            context.error,
            context.error.__traceback__,
        ) if context.error else None,
    )


# -------------------- ЗАПУСК --------------------

def main():
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render.")

    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError(
            "Не задано SUPABASE_URL або SUPABASE_SERVICE_ROLE_KEY у Render."
        )

    render_url = os.getenv(
        "RENDER_EXTERNAL_URL", ""
    ).strip().rstrip("/")
    port = int(os.getenv("PORT", "10000"))

    if not render_url:
        raise RuntimeError("Не задано RENDER_EXTERNAL_URL у Render.")

    application = Application.builder().token(TOKEN).build()

    order_handler = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            CallbackQueryHandler(begin_order, pattern="^order$"),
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
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_quantity)
            ],
            CONFIRM: [
                CallbackQueryHandler(
                    confirm_order, pattern="^confirm_order$"
                )
            ],
        },
        fallbacks=[
            CallbackQueryHandler(cancel_order, pattern="^cancel_order$"),
            CommandHandler("cancel", cancel),
            CommandHandler("start", start),
        ],
        allow_reentry=True,
    )

    application.add_handler(order_handler)
    application.add_handler(
        CallbackQueryHandler(buttons, pattern="^(catalog|contacts)$")
    )

    application.add_handler(CommandHandler("publish", publish))
    application.add_handler(CommandHandler("catalog", catalog_command))
    application.add_handler(CommandHandler("myid", myid))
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
