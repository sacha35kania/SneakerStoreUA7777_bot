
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

                # Повторюємо надсилання, якщо Telegram обмежує швидкість
                sent = False

                for attempt in range(3):
                    try:
                        await context.bot.send_photo(
                            chat_id=int(CHANNEL_ID),
                            photo=product["image_url"],
                            caption=caption,
                            reply_markup=keyboard,
                        )
                        sent = True
                        break

                    except RetryAfter as error:
                        if attempt == 2:
                            raise

                        delay = error.retry_after
                        if hasattr(delay, "total_seconds"):
                            delay = delay.total_seconds()

                        wait_seconds = max(1, float(delay) + 1)

                        logging.warning(
                            "Telegram обмежив публікацію. "
                            "Очікування %s секунд.",
                            wait_seconds,
                        )

                        await asyncio.sleep(wait_seconds)

                if not sent:
                    raise RuntimeError("Не вдалося надіслати фото")

                # Позначаємо товар опублікованим тільки після успіху
                supabase.table("products").update(
                    {"telegram_published": True}
                ).eq("id", product["id"]).execute()

                published += 1

                # Пауза між товарами
                await asyncio.sleep(3)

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
            "❌ Помилка завантаження каталогу. "
            "Перевір журнали Render."
        )
