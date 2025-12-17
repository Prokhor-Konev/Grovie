from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    CommandHandler, MessageHandler, ConversationHandler,
    filters, ContextTypes, CallbackQueryHandler
)
from src.db import get_user, get_group
from src.utils.utilites import get_role_name
from src.services import NotificationService
from src.decorators import auth_required

# Состояния диалога
SELECT_RECIPIENT, GET_MESSAGE, CONFIRM_SEND = range(3)

# Глобальный список для хранения сообщений, которые нужно удалить
messages_to_delete = {}


@auth_required(required_roles=['MANAGER', 'PROFESSOR', 'ADMIN'])
async def notify_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало команды /notify - выбор получателей"""
    # Сохраняем ID начального сообщения для последующего удаления
    initial_message = await update.message.reply_text(
        "🔄 <b>Подготовка к отправке уведомления...</b>",
        parse_mode='HTML'
    )

    # Сохраняем сообщение для удаления
    chat_id = update.effective_chat.id
    if chat_id not in messages_to_delete:
        messages_to_delete[chat_id] = []
    messages_to_delete[chat_id].append(initial_message.message_id)

    user = get_user(chat_id)

    context.user_data['notify_data'] = {
        'sender_name': user.get('name', 'Неизвестный пользователь'),
        'sender_chat_id': chat_id,
        'sender_roles': user.get('roles', []),
        'messages_to_delete': [initial_message.message_id],
        'final_message_id': None  # ID финального сообщения (не будем удалять)
    }

    # Создаем клавиатуру для выбора получателей
    keyboard = []

    # 1. Своя группа (для старост)
    if 'MANAGER' in user.get('roles', []) and user.get('group_uuid'):
        keyboard.append([
            InlineKeyboardButton(
                "👥 Моя группа", callback_data="recipient_my_group")
        ])

    # 2. Все пользователи (для преподавателей и админов)
    if 'PROFESSOR' in user.get('roles', []) or 'ADMIN' in user.get('roles', []):
        keyboard.append([
            InlineKeyboardButton("📢 Все пользователи",
                                 callback_data="recipient_all_users")
        ])

    # 3. Выбор роли (для преподавателей и админов)
    if 'PROFESSOR' in user.get('roles', []) or 'ADMIN' in user.get('roles', []):
        keyboard.append([
            InlineKeyboardButton(
                "👨‍🎓 По роли", callback_data="recipient_by_role")
        ])

    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel")])

    reply_markup = InlineKeyboardMarkup(keyboard)

    # Отправляем сообщение с выбором
    selection_message = await update.message.reply_text(
        "📢 <b>Кому отправить уведомление?</b>\n\n"
        "Выберите вариант из списка ниже:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    # Сохраняем это сообщение для удаления
    context.user_data['notify_data']['messages_to_delete'].append(
        selection_message.message_id)
    messages_to_delete[chat_id].append(selection_message.message_id)

    return SELECT_RECIPIENT


async def handle_recipient_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик выбора получателей"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Отправка уведомления отменена.")
        await cleanup_messages(query.message.chat_id, context)
        return ConversationHandler.END

    # ВАЖНОЕ ИСПРАВЛЕНИЕ: Сохраняем правильный тип получателя
    if query.data.startswith("role_"):
        # Для выбора роли - сохраняем recipient_type как 'recipient_by_role'
        context.user_data['notify_data']['recipient_type'] = "recipient_by_role"
        role = query.data.replace("role_", "")
        role_name = get_role_name(role)
        context.user_data['notify_data']['role'] = role

        await query.edit_message_text(
            f"👨‍🎓 <b>Отправка уведомления {role_name.lower()}</b>\n\n"
            f"Введите текст уведомления:",
            parse_mode='HTML'
        )
        return GET_MESSAGE
    else:
        # Для других вариантов сохраняем как есть
        context.user_data['notify_data']['recipient_type'] = query.data

    # В зависимости от типа получателя запрашиваем дополнительную информацию
    if query.data == "recipient_my_group":
        # Для своей группы - сразу запрашиваем сообщение
        user = get_user(context.user_data['notify_data']['sender_chat_id'])
        group = get_group(user.get('group_uuid')) if user and user.get(
            'group_uuid') else None

        if group:
            context.user_data['notify_data']['group_uuid'] = group['uuid']
            context.user_data['notify_data']['group_name'] = group['name']
            await query.edit_message_text(
                f"👥 <b>Отправка уведомления своей группе</b>\n"
                f"<i>Группа: {group['name']}</i>\n\n"
                f"Введите текст уведомления:",
                parse_mode='HTML'
            )
        else:
            await query.edit_message_text(
                "❌ Не удалось определить вашу группу.\n"
                "Возможно, вы не привязаны к группе или произошла ошибка."
            )
            return ConversationHandler.END
        return GET_MESSAGE

    elif query.data == "recipient_all_users":
        await query.edit_message_text(
            "📢 <b>Отправка уведомления всем пользователям</b>\n\n"
            "Введите текст уведомления:",
            parse_mode='HTML'
        )
        return GET_MESSAGE

    elif query.data == "recipient_by_role":
        # Показываем выбор роли
        keyboard = [
            [InlineKeyboardButton(
                "👨‍🎓 Студенты", callback_data="role_STUDENT")],
            [InlineKeyboardButton(
                "👩‍🏫 Старосты", callback_data="role_MANAGER")],
            [InlineKeyboardButton("🧑‍🏫 Преподаватели",
                                  callback_data="role_PROFESSOR")],
            [InlineKeyboardButton("🧑‍💼 Администраторы",
                                  callback_data="role_ADMIN")],
            [InlineKeyboardButton(
                "↩️ Назад", callback_data="back_to_recipients")]
        ]

        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            "👨‍🎓 <b>Выберите роль пользователей:</b>",
            reply_markup=reply_markup,
            parse_mode='HTML'
        )
        return SELECT_RECIPIENT

    elif query.data == "back_to_recipients":
        # Возвращаемся к выбору получателей
        return await notify_command(update, context)

    return SELECT_RECIPIENT


async def get_notification_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получение текста уведомления"""
    message_text = update.message.text

    if not message_text or message_text.strip() == "":
        await update.message.reply_text(
            "❌ Сообщение не может быть пустым. Введите текст уведомления:"
        )
        return GET_MESSAGE

    # Сохраняем ID сообщения пользователя для удаления
    chat_id = update.effective_chat.id
    if chat_id not in messages_to_delete:
        messages_to_delete[chat_id] = []
    messages_to_delete[chat_id].append(update.message.message_id)

    context.user_data['notify_data']['message'] = message_text

    # Показываем подтверждение
    recipient_info = ""
    recipient_type = context.user_data['notify_data']['recipient_type']

    if recipient_type == "recipient_my_group":
        group_name = context.user_data['notify_data'].get(
            'group_name', 'Неизвестная группа')
        recipient_info = f"👥 <b>Получатели:</b> Моя группа ({group_name})"

    elif recipient_type == "recipient_all_users":
        recipient_info = "📢 <b>Получатели:</b> Все пользователи"

    elif recipient_type == "recipient_by_role":
        role = context.user_data['notify_data'].get('role', 'STUDENT')
        role_name = get_role_name(role)
        recipient_info = f"👨‍🎓 <b>Получатели:</b> {role_name}"

    # Обрезаем длинное сообщение для предпросмотра
    preview_message = message_text[:200] + \
        "..." if len(message_text) > 200 else message_text

    keyboard = [
        [
            InlineKeyboardButton("✅ Отправить", callback_data="confirm_send"),
            InlineKeyboardButton("✏️ Изменить текст",
                                 callback_data="edit_message")
        ],
        [
            InlineKeyboardButton("❌ Отмена", callback_data="cancel")
        ]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    preview_msg = await update.message.reply_text(
        f"📢 <b>Предварительный просмотр уведомления</b>\n\n"
        f"{recipient_info}\n\n"
        f"<b>Сообщение:</b>\n{preview_message}\n\n"
        f"<i>Всего символов: {len(message_text)}</i>",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    # Сохраняем для удаления
    messages_to_delete[chat_id].append(preview_msg.message_id)
    context.user_data['notify_data']['messages_to_delete'].append(
        preview_msg.message_id)

    context.user_data['notify_data']['full_message'] = message_text

    return CONFIRM_SEND


async def handle_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик подтверждения отправки"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Отправка уведомления отменена.")
        await cleanup_messages(query.message.chat_id, context)
        return ConversationHandler.END

    elif query.data == "edit_message":
        await query.edit_message_text(
            "✏️ <b>Введите новый текст уведомления:</b>",
            parse_mode='HTML'
        )
        return GET_MESSAGE

    elif query.data == "confirm_send":
        # Отправляем уведомление
        await query.edit_message_text("🔄 <b>Отправка уведомлений...</b>", parse_mode='HTML')

        notify_data = context.user_data['notify_data']
        notification_service = NotificationService(context.bot)

        recipient_type = notify_data['recipient_type']
        message = notify_data['full_message']
        results = {}

        # ДОБАВИМ ПОДРОБНУЮ ОТЛАДКУ
        print(f"\n=== НАЧАЛО ОТПРАВКИ УВЕДОМЛЕНИЯ ===")
        print(f"Тип получателей: {recipient_type}")
        print(f"Данные уведомления: {notify_data}")
        print(f"Текст сообщения (первые 100 символов): {message[:100]}")

        try:
            # ИСКЛЮЧАЕМ отправителя из получателей
            exclude_chat_ids = [notify_data['sender_chat_id']]

            if recipient_type == "recipient_my_group":
                group_uuid = notify_data.get('group_uuid')
                if group_uuid:
                    print(f"Отправка группе: {group_uuid}")
                    results = await notification_service.send_to_group_users(
                        group_uuid=group_uuid,
                        message=message,
                        exclude_chat_ids=exclude_chat_ids,
                        parse_mode='HTML'
                    )
                else:
                    await query.edit_message_text("❌ Не удалось определить вашу группу.")
                    return ConversationHandler.END

            elif recipient_type == "recipient_all_users":
                print("Отправка всем пользователям")
                results = await notification_service.send_to_all_users(
                    message=message,
                    exclude_chat_ids=exclude_chat_ids,
                    parse_mode='HTML'
                )

            elif recipient_type == "recipient_by_role":
                role = notify_data.get('role', 'STUDENT')
                print(f"\n=== ОТПРАВКА ПО РОЛИ ===")
                print(f"Роль: {role}")
                print(f"Отправитель (исключаем): {exclude_chat_ids}")

                # Проверяем базу данных прямо здесь
                from src.db import list_users
                all_users = list_users()
                print(f"Всего пользователей в БД: {len(all_users)}")

                # Ищем пользователей с ролью STUDENT
                student_users = []
                for user in all_users:
                    user_roles = user.get('roles', [])
                    print(
                        f"Пользователь {user.get('chat_id')}: roles={user_roles}, type={type(user_roles)}")
                    if 'STUDENT' in user_roles:
                        student_users.append(user)
                        print(f"  ✓ Найден студент: {user.get('name')}")

                print(f"Найдено студентов: {len(student_users)}")

                results = await notification_service.send_to_role_users(
                    role=role,
                    message=message,
                    exclude_chat_ids=exclude_chat_ids,
                    parse_mode='HTML'
                )

                print(f"Результаты отправки: {results}")

            # Формируем отчет об отправке с текстом уведомления
            success = results.get('success', 0)
            failed = results.get('failed', 0)
            total = results.get('total', 0)

            # Получаем краткую версию сообщения для отчета
            short_message = message[:100] + \
                "..." if len(message) > 100 else message

            report_text = (
                f"✅ <b>Уведомления отправлены!</b>\n\n"
                f"📊 <b>Статистика отправки:</b>\n"
                f"• Успешно: {success}\n"
                f"• Не удалось: {failed}\n"
                f"• Всего получателей: {total}\n\n"
                f"💬 <b>Отправленное сообщение:</b>\n"
                f"<i>{short_message}</i>"
            )

            if total == 0:
                report_text += "\n\n⚠️ <i>Не найдено получателей для отправки.</i>"
            elif failed > 0:
                report_text += "\n\n⚠️ <i>Некоторые уведомления не были доставлены.</i>"

            # Редактируем текущее сообщение с результатом
            await query.edit_message_text(
                report_text,
                parse_mode='HTML'
            )

            # Сохраняем ID финального сообщения
            context.user_data['notify_data']['final_message_id'] = query.message.message_id

        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            print(f"\n=== ОШИБКА ПРИ ОТПРАВКЕ ===")
            print(f"Ошибка: {e}")
            print(f"Трассировка: {error_details}")

            error_msg = await query.edit_message_text(
                f"❌ <b>Ошибка при отправке уведомлений:</b>\n\n"
                f"{str(e)[:200]}",
                parse_mode='HTML'
            )
            context.user_data['notify_data']['final_message_id'] = error_msg.message_id

        # Удаляем все промежуточные сообщения, КРОМЕ финального
        await cleanup_messages(query.message.chat_id, context, keep_final=True)

        return ConversationHandler.END

    return CONFIRM_SEND


async def cancel_notify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена отправки уведомления"""
    query = update.callback_query
    if query:
        cancel_msg = await query.edit_message_text("❌ Отправка уведомления отменена.")
        # Сохраняем ID сообщения об отмене (не удаляем его)
        if 'notify_data' in context.user_data:
            context.user_data['notify_data']['final_message_id'] = cancel_msg.message_id
        # Удаляем остальные сообщения
        await cleanup_messages(query.message.chat_id, context, keep_final=True)
    else:
        await update.message.reply_text("❌ Отправка уведомления отменена.")
        await cleanup_messages(update.effective_chat.id, context)

    return ConversationHandler.END


async def cleanup_messages(chat_id: int, context: ContextTypes.DEFAULT_TYPE = None, keep_final: bool = False):
    """Удаляет все сохраненные сообщения для чата, кроме финального"""
    try:
        final_message_id = None
        if context and 'notify_data' in context.user_data:
            final_message_id = context.user_data['notify_data'].get(
                'final_message_id')

        if chat_id in messages_to_delete and messages_to_delete[chat_id]:
            # Удаляем сообщения по одному, кроме финального
            from telegram.error import BadRequest
            messages_to_remove = []

            for msg_id in messages_to_delete[chat_id]:
                # Если это финальное сообщение и нужно его сохранить - пропускаем
                if keep_final and msg_id == final_message_id:
                    continue

                try:
                    await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
                except BadRequest:
                    # Сообщение уже удалено или недоступно
                    pass
                finally:
                    messages_to_remove.append(msg_id)

            # Удаляем обработанные сообщения из списка
            for msg_id in messages_to_remove:
                if msg_id in messages_to_delete[chat_id]:
                    messages_to_delete[chat_id].remove(msg_id)

        # Также очищаем сообщения из context.user_data если они есть
        if context and 'notify_data' in context.user_data:
            msg_ids = context.user_data['notify_data'].get(
                'messages_to_delete', [])
            for msg_id in msg_ids:
                # Пропускаем финальное сообщение
                if keep_final and msg_id == final_message_id:
                    continue

                try:
                    await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
                except BadRequest:
                    pass
            # Очищаем список, оставляя только финальное сообщение если нужно
            if keep_final and final_message_id:
                context.user_data['notify_data']['messages_to_delete'] = [
                    final_message_id]
            else:
                context.user_data['notify_data']['messages_to_delete'] = []

    except Exception as e:
        # Игнорируем ошибки при удалении
        pass


# Создаем обработчик
notify_handler = ConversationHandler(
    entry_points=[CommandHandler('notify', notify_command)],
    states={
        SELECT_RECIPIENT: [
            CallbackQueryHandler(
                handle_recipient_selection,
                pattern=r'^(recipient_|role_|back_to_recipients|cancel)'
            )
        ],
        GET_MESSAGE: [
            MessageHandler(filters.TEXT & ~filters.COMMAND,
                           get_notification_message)
        ],
        CONFIRM_SEND: [
            CallbackQueryHandler(
                handle_confirmation,
                pattern=r'^(confirm_send|edit_message|cancel)'
            )
        ]
    },
    fallbacks=[
        CommandHandler('cancel', cancel_notify)
    ],
    allow_reentry=True
)

handler = notify_handler
