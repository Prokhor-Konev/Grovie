from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    MessageHandler,
    filters, ContextTypes,
    CallbackQueryHandler,
)
from src.db import get_user
from src.managers import SessionManager
from datetime import datetime
import asyncio


async def handle_student_geolocation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик геолокации от студентов (НЕ старост)"""
    user = get_user(update.effective_chat.id)

    if not user or not user.get('authorized') or not user.get('group_uuid'):
        return

    # Проверяем, является ли пользователь старостой
    if 'MANAGER' in user.get('roles', []):
        # Это староста - пропускаем, его геолокацию обработает основной хендлер
        return

    # Ищем активные сессии геолокации для группы пользователя
    active_sessions = SessionManager.get_active_sessions_for_group(
        user['group_uuid'])
    geolocation_sessions = {sid: sess for sid, sess in active_sessions.items()
                            if sess.get('type') == 'geolocation' and sess.get('active', True)}

    if not geolocation_sessions:
        # Нет активных сессий
        return

    if not update.message or not update.message.location:
        return

    location = update.message.location

    # Для каждой активной сессии сохраняем геолокацию
    for session_id, session in geolocation_sessions.items():
        # Проверяем, что староста уже отправил свою геолокацию
        if not session.get('manager_location'):
            continue  # Ждем пока староста отправит свою геолокацию

        # Обновляем сессию
        student_locations = session.get('student_locations', {})
        student_locations[user['uuid']] = {
            'latitude': location.latitude,
            'longitude': location.longitude,
            'name': user.get('name', 'Студент'),
            'timestamp': datetime.now().isoformat()
        }

        SessionManager.update_session(session_id, {
            'student_locations': student_locations
        })

    # Удаляем сообщение с геолокацией
    try:
        await update.message.delete()
    except:
        pass

    # Отправляем подтверждение
    confirm_msg = await update.message.reply_text("✅ Ваша геолокация получена.")

    # Удаляем подтверждение через 3 секунды
    await asyncio.sleep(3)
    try:
        await confirm_msg.delete()
    except:
        pass


async def handle_student_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик фото от студентов для онлайн-отметки"""
    user = get_user(update.effective_chat.id)

    if not user or not user.get('authorized') or not user.get('group_uuid'):
        return

    # Проверяем, является ли пользователь старостой
    if 'MANAGER' in user.get('roles', []):
        # Это староста - пропускаем
        return

    # Ищем активные сессии онлайн-отметки для группы пользователя
    active_sessions = SessionManager.get_active_sessions_for_group(
        user['group_uuid'])
    online_sessions = {sid: sess for sid, sess in active_sessions.items()
                       if sess.get('type') == 'online' and sess.get('active', True)}

    if not online_sessions:
        # Нет активных сессий
        return

    if not update.message or not update.message.photo:
        return

    photo_id = update.message.photo[-1].file_id

    # Для каждой активной сессии сохраняем фото
    for session_id, session in online_sessions.items():
        manager_chat_id = session.get('manager_chat_id')

        if not manager_chat_id:
            continue

        # Сохраняем информацию о фото
        photos = session.get('photos', {})
        photos[user['uuid']] = {
            'photo_id': photo_id,
            'name': user.get('name', 'Студент'),
            'timestamp': datetime.now().isoformat()
        }

        SessionManager.update_session(session_id, {
            'photos': photos
        })

        # Пересылаем фото старосте с кнопками
        keyboard = [
            [
                InlineKeyboardButton(
                    "✅ Подтвердить", callback_data=f"confirm_online_{session_id}_{user['uuid']}"),
                InlineKeyboardButton(
                    "❌ Отклонить", callback_data=f"reject_online_{session_id}_{user['uuid']}")
            ]
        ]

        reply_markup = InlineKeyboardMarkup(keyboard)

        try:
            # Пересылаем фото
            await context.bot.send_photo(
                chat_id=manager_chat_id,
                photo=photo_id,
                caption=f"📸 Подтверждение от {user.get('name', 'Студента')}",
                reply_markup=reply_markup
            )
        except Exception as e:
            print(f"Ошибка при отправке фото: {e}")

    # Удаляем сообщение студента
    try:
        await update.message.delete()
    except:
        pass

    # Отправляем подтверждение студенту
    confirm_msg = await update.message.reply_text("✅ Ваше фото отправлено на проверку.")

    # Удаляем подтверждение через 3 секунды
    await asyncio.sleep(3)
    try:
        await confirm_msg.delete()
    except:
        pass


async def handle_online_confirmation_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback для подтверждения онлайн-отметки"""
    query = update.callback_query
    await query.answer()

    if query.data.startswith("confirm_online_"):
        # Формат: confirm_online_{session_id}_{user_uuid}
        parts = query.data.replace("confirm_online_", "").split("_")
        if len(parts) >= 2:
            session_id = parts[0]
            # На случай если в UUID есть подчеркивания
            user_uuid = "_".join(parts[1:])

            session = SessionManager.get_session(session_id)
            if session and session.get('type') == 'online':
                confirmations = session.get('confirmations', {})
                confirmations[user_uuid] = True

                SessionManager.update_session(session_id, {
                    'confirmations': confirmations
                })

                await query.edit_message_caption(f"✅ Подтверждено")

    elif query.data.startswith("reject_online_"):
        # Формат: reject_online_{session_id}_{user_uuid}
        parts = query.data.replace("reject_online_", "").split("_")
        if len(parts) >= 2:
            session_id = parts[0]
            user_uuid = "_".join(parts[1:])

            session = SessionManager.get_session(session_id)
            if session and session.get('type') == 'online':
                confirmations = session.get('confirmations', {})
                confirmations[user_uuid] = False

                SessionManager.update_session(session_id, {
                    'confirmations': confirmations
                })

                await query.edit_message_caption(f"❌ Отклонено")

# Регистрируем обработчики
student_geolocation_handler = MessageHandler(
    filters.LOCATION, handle_student_geolocation)
student_photo_handler = MessageHandler(filters.PHOTO, handle_student_photo)
online_confirmation_handler = CallbackQueryHandler(
    handle_online_confirmation_callback,
    pattern=r'^(confirm_online_|reject_online_)'
)
