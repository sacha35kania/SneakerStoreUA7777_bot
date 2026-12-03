async def publish_catalog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_channel_admin(update, context):
        return

    if not supabase:
        await update.message.reply_text("CRM тимчасово недоступна.")
        return

    await update.message.reply_text("🔄 Завантажую товари з каталогу...")

    published = 0

    try:
        result = (
            supabase.table("products")
            .select("id,name,price,stock,size,image_url,description")
            .eq("is_active", True)
            .eq("telegram_published", False)
            .gt("stock", 0)
            .order("created_at")
            .limit(50)
            .execute()
        )

        products = [
            p for p in (result.data or [])
            if p.get("image_url")
        ][:10]

        if not products:
            await update.message.reply_text(
                "Немає нових товарів для публікації."
            )
            return

        for product in products:
            sizes_result = (
                supabase.table("product_sizes")
                .select("size,stock")
                .eq("product_id", product["id"])
                .execute()
            )

            sizes = [
                f"{s['size']} (залишок: {s['stock']})"
                for s in (sizes_result.data or [])
                if int(s.get("stock") or 0) > 0
            ]

            if not sizes and int(product.get("stock") or 0) > 0:
                sizes = [
                    f"{product.get('size') or 'Уточнюйте'} "
                    f"(залишок: {product['stock']})"
                ]

            price = float(product.get("price") or 0)

            caption = (
                f"👟 {product.get('name', 'Взуття')}\n\n"
                f"💰 Ціна: {price:.2f} грн\n"
                f"📏 Розміри:\n"
                + ("\n".join(sizes) if sizes else "Уточнюйте наявність")
                + "\n\n💙💛 Магазин взуття на твої ніжки"
            )

            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "🛍 Замовити",
                    callback_data="order"
                )
            ]])

            try:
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
                logging.exception(
                    "Не вдалося опублікувати товар %s",
                    product.get("id")
                )

        await update.message.reply_text(
            f"✅ Опубліковано товарів: {published}\n"
            "Для наступних товарів запусти /publish ще раз."
        )

    except Exception:
        logging.exception("Помилка автоматичної публікації")
        await update.message.reply_text(
            "❌ Помилка завантаження каталогу. Перевір журнали Render."
        )
