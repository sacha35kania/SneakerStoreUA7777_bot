
async def list_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_channel_admin(update, context):
        return

    if not supabase:
        await update.message.reply_text("CRM тимчасово недоступна.")
        return

    try:
        result = (
            supabase.table("orders")
            .select(
                "id,order_number,customer_name,phone,"
                "product_name,total,created_at"
            )
            .eq("status", "new")
            .order("created_at", desc=True)
            .limit(10)
            .execute()
        )

        orders = result.data or []

        if not orders:
            await update.message.reply_text(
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

            text = (
                f"🛍 ЗАМОВЛЕННЯ №{order.get('order_number', '—')}\n\n"
                f"Ім'я: {order.get('customer_name') or '—'}\n"
                f"Телефон: {order.get('phone') or '—'}\n"
                f"Товар: {order.get('product_name') or '—'}\n"
            )

            for item in items:
                text += (
                    f"\n• {item.get('product_name') or 'Товар'}"
                    f"\n  Розмір: {item.get('size') or '—'}"
                    f"\n  Кількість: {item.get('quantity') or 0}"
                    f"\n  Ціна: {item.get('price') or 0} грн\n"
                )

            text += (
                f"\nСума: {order.get('total') or 0} грн"
                f"\nСтатус: {order.get('created_at') or '—'}"
            )

            await update.message.reply_text(text)

    except Exception:
        logging.exception("Помилка отримання нових замовлень")
        await update.message.reply_text(
            "Не вдалося завантажити замовлення з CRM."
        )
