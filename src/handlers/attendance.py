from src.managers import SessionManager
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    CommandHandler, MessageHandler, ConversationHandler,
    filters, ContextTypes,
    CallbackQueryHandler,
)
from src.db import get_user, get_group, list_users, update_user
from src.services import AttendanceService, ScheduleService, NotificationService
from src.decorators import auth_required
from src.utils.utilites import calculate_distance
from datetime import datetime, timedelta
import asyncio


class MessageManager:
    """Менеджер для управления сообщениями в процессе отметки"""

    @staticmethod
    def save_message_ids(context, message_ids: list):
        """Сохраняет ID сообщений для последующего удаления"""
        if 'message_ids_to_delete' not in context.user_data:
            context.user_data['message_ids_to_delete'] = []
        context.user_data['message_ids_to_delete'].extend(message_ids)

    @staticmethod
    async def cleanup_messages(update, context, keep_final: bool = False):
        """Удаляет сохраненные сообщения"""
        if 'message_ids_to_delete' not in context.user_data:
            return

        chat_id = update.effective_chat.id
        messages_to_delete = context.user_data['message_ids_to_delete'].copy()

        for msg_id in messages_to_delete:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
                if msg_id in context.user_data['message_ids_to_delete']:
                    context.user_data['message_ids_to_delete'].remove(msg_id)
            except:
                pass

        if not keep_final:
            context.user_data['message_ids_to_delete'] = []

    @staticmethod
    def add_message_to_delete(context, message_id: int):
        """Добавляет ID сообщения для удаления"""
        if 'message_ids_to_delete' not in context.user_data:
            context.user_data['message_ids_to_delete'] = []
        context.user_data['message_ids_to_delete'].append(message_id)


# Состояния диалога
SELECT_MODE = 1
SELECT_DAY = 2
SELECT_PAIR = 3
MANUAL_MARK = 4
GEOLOCATION_WAIT = 5
ONLINE_WAIT = 6

# Хранение геолокационных данных (временное, между пользователями)
geolocation_sessions = {}
online_sessions = {}

# Вспомогательные функции


def get_weekday_name(weekday: int) -> str:
    """Возвращает название дня недели"""
    weekdays = {
        1: "Понедельник",
        2: "Вторник",
        3: "Среда",
        4: "Четверг",
        5: "Пятница",
        6: "Суббота",
        7: "Воскресенье"
    }
    return weekdays.get(weekday, f"День {weekday}")


def is_within_time_limit(start_time_iso: str, timeout_minutes: int = 30) -> bool:
    """Проверяет, находится ли текущее время в пределах лимита"""
    if not start_time_iso:
        return False

    try:
        start_time = datetime.fromisoformat(start_time_iso)
        current_time = datetime.now()
        time_limit = start_time + timedelta(minutes=timeout_minutes)

        return current_time <= time_limit
    except:
        return False


class MessageManager:
    """Менеджер для управления сообщениями в процессе отметки"""

    @staticmethod
    def save_message_ids(context, message_ids: list):
        """Сохраняет ID сообщений для последующего удаления"""
        if 'message_ids_to_delete' not in context.user_data:
            context.user_data['message_ids_to_delete'] = []
        context.user_data['message_ids_to_delete'].extend(message_ids)

    @staticmethod
    async def cleanup_messages(update, context, keep_final: bool = False):
        """Удаляет сохраненные сообщения"""
        if 'message_ids_to_delete' not in context.user_data:
            return

        chat_id = update.effective_chat.id
        messages_to_delete = context.user_data['message_ids_to_delete'].copy()

        for msg_id in messages_to_delete:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
                if msg_id in context.user_data['message_ids_to_delete']:
                    context.user_data['message_ids_to_delete'].remove(msg_id)
            except:
                pass

        if not keep_final:
            context.user_data['message_ids_to_delete'] = []

    @staticmethod
    def add_message_to_delete(context, message_id: int):
        """Добавляет ID сообщения для удаления"""
        if 'message_ids_to_delete' not in context.user_data:
            context.user_data['message_ids_to_delete'] = []
        context.user_data['message_ids_to_delete'].append(message_id)


@auth_required(required_roles=['MANAGER'])
async def attendance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало команды /attendance - выбор режима отметки"""
    user = get_user(update.effective_chat.id)
    group = get_group(user['group_uuid']) if user else None

    if not group:
        await update.message.reply_text("❌ Не удалось определить вашу группу.")
        return ConversationHandler.END

    # Сохраняем ID начального сообщения
    MessageManager.add_message_to_delete(context, update.message.message_id)

    keyboard = [
        [InlineKeyboardButton("📝 Отметить группу вручную",
                              callback_data="mode_manual")],
        [InlineKeyboardButton("📍 Отметить группу геолокацией",
                              callback_data="mode_geolocation")],
        [InlineKeyboardButton("💻 Отметить группу онлайн",
                              callback_data="mode_online")],
        [InlineKeyboardButton("❌ Отмена", callback_data="cancel")]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    message = await update.message.reply_text(
        f"📊 <b>Отметка посещаемости - {group['name']}</b>\n\n"
        "Выберите режим отметки:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    MessageManager.add_message_to_delete(context, message.message_id)

    return SELECT_MODE


async def handle_mode_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик выбора режима"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Отметка посещаемости отменена.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    user = get_user(query.from_user.id)
    group = get_group(user['group_uuid']) if user else None

    if not group:
        await query.edit_message_text("❌ Не удалось определить вашу группу.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    context.user_data['mode'] = query.data.replace("mode_", "")
    context.user_data['group_uuid'] = group['uuid']
    context.user_data['group_name'] = group['name']
    context.user_data['manager_chat_id'] = query.from_user.id
    context.user_data['manager_uuid'] = user['uuid']

    # Получаем расписание группы
    schedule_service = ScheduleService()
    schedule = schedule_service.get_schedule_with_add(group['uuid'])

    if not schedule:
        await query.edit_message_text("❌ У вашей группы нет расписания.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    context.user_data['schedule_uuid'] = schedule['uuid']

    if query.data == "mode_manual":
        return await show_day_selection(update, context)
    elif query.data == "mode_geolocation":
        return await start_geolocation_mode(update, context)
    elif query.data == "mode_online":
        return await start_online_mode(update, context)

    return SELECT_MODE


async def show_day_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает выбор дня для ручной отметки"""
    query = update.callback_query
    schedule_service = ScheduleService()

    group_service = schedule_service.get_group_schedule_service(
        context.user_data['group_uuid']
    )

    if not group_service:
        await query.edit_message_text("❌ Ошибка получения расписания.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    # Получаем текущую неделю
    week_schedule = group_service.get_week_schedule(0)

    # Создаем клавиатуру с днями недели
    keyboard = []

    for i, day in enumerate(week_schedule['days']):
        date_obj = datetime.fromisoformat(day['date'])
        day_name = get_weekday_name(day['weekday'])
        date_str = date_obj.strftime('%d.%m')
        pairs_count = len(day['pairs'])

        if pairs_count > 0:
            button_text = f"{day_name} {date_str} ({pairs_count} пар)"
            keyboard.append([InlineKeyboardButton(
                button_text, callback_data=f"day_{i}")])

    if not keyboard:
        await query.edit_message_text("❌ На этой неделе нет пар.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel")])

    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "📅 <b>Выберите день для отметки:</b>",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    return SELECT_DAY


async def handle_day_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик выбора дня"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Отметка посещаемости отменена.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    day_index = int(query.data.replace("day_", ""))
    context.user_data['day_index'] = day_index

    return await show_pair_selection(update, context)


async def show_pair_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает выбор пары для ручной отметки"""
    query = update.callback_query
    schedule_service = ScheduleService()

    group_service = schedule_service.get_group_schedule_service(
        context.user_data['group_uuid']
    )

    if not group_service:
        await query.edit_message_text("❌ Ошибка получения расписания.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    week_schedule = group_service.get_week_schedule(0)
    selected_day = week_schedule['days'][context.user_data['day_index']]

    # Получаем номер недели из расписания
    week_info = week_schedule['week_info']
    context.user_data['week_number'] = week_info['week_number']
    context.user_data['weekday'] = selected_day['weekday']

    # Формируем информацию о парах
    pairs_text = ""
    for pair in selected_day['pairs']:
        time_from = datetime.fromisoformat(pair['timeFrom']).strftime('%H:%M')
        time_to = datetime.fromisoformat(pair['timeTo']).strftime('%H:%M')
        lesson_type = "💻 Онлайн" if pair['building'] == 'ONLINE' else "🏫 Очно"

        pairs_text += (
            f"<b>Пара {pair['pair_number']}</b>\n"
            f"⏰ {time_from} - {time_to}\n"
            f"📚 {pair['name']}\n"
            f"📝 {lesson_type}\n"
            f"──────────────\n"
        )

    # Создаем клавиатуру с парами
    keyboard = []
    for pair in selected_day['pairs']:
        time_from = datetime.fromisoformat(pair['timeFrom']).strftime('%H:%M')
        time_to = datetime.fromisoformat(pair['timeTo']).strftime('%H:%M')
        button_text = f"Пара №{pair['pair_number']} ({time_from} - {time_to})"
        keyboard.append([InlineKeyboardButton(
            button_text, callback_data=f"pair_{pair['pair_number']}"
        )])

    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel")])

    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        f"📅 <b>Расписание на {get_weekday_name(selected_day['weekday'])}:</b>\n\n"
        f"{pairs_text}\n"
        f"<b>Выберите пару для отметки:</b>",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    return SELECT_PAIR


async def handle_pair_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик выбора пары"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Отметка посещаемости отменена.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    pair_number = int(query.data.replace("pair_", ""))
    context.user_data['pair_number'] = pair_number

    # Получаем текущую отметку посещаемости для студентов
    attendance_service = AttendanceService()
    context.user_data['attendance_service'] = attendance_service

    # Получаем всех User'ов группы (только авторизованных)
    all_users = list_users()
    group_users = [user for user in all_users
                   if user.get('group_uuid') == context.user_data['group_uuid']
                   and user.get('authorized')]

    # Сортируем по имени
    group_users.sort(key=lambda x: x.get('name', ''))

    # Сохраняем список User'ов (только с авторизованными пользователями)
    context.user_data['group_users'] = group_users

    # Получаем текущие отметки
    user_attendance = {}
    for user in group_users:
        # Проверяем существующую отметку
        schedule_day_uuid = attendance_service.get_schedule_day_uuid_by_pair(
            context.user_data['schedule_uuid'],
            context.user_data['week_number'],
            context.user_data['weekday'],
            pair_number
        )

        if schedule_day_uuid:
            attendance_day = attendance_service.get_attendance_day_by_schedule(
                user['uuid'], schedule_day_uuid
            )
            user_attendance[user['uuid']
                            ] = attendance_day['attended'] if attendance_day else False
        else:
            user_attendance[user['uuid']] = False

    context.user_data['user_attendance'] = user_attendance

    return await show_manual_marking(update, context)


async def show_manual_marking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает список студентов для ручной отметки"""
    query = update.callback_query
    group_users = context.user_data['group_users']
    user_attendance = context.user_data['user_attendance']

    if not group_users:
        await query.edit_message_text(
            "❌ В вашей группе нет авторизованных пользователей.\n"
            "Попросите студентам авторизоваться через /auth"
        )
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    # Создаем клавиатуру с пользователями
    keyboard = []

    for i, user in enumerate(group_users):
        is_present = user_attendance.get(user['uuid'], False)
        emoji = "✅" if is_present else "❌"

        # Сокращаем длинное имя если нужно
        name = user.get('name', f'Студент {i+1}')
        if len(name) > 20:
            name = name[:17] + "..."

        button_text = f"{emoji} {name}"

        keyboard.append([InlineKeyboardButton(
            button_text, callback_data=f"toggle_{user['uuid']}"
        )])

    # Кнопки управления
    keyboard.append([
        InlineKeyboardButton("💾 Сохранить", callback_data="save_marks"),
        InlineKeyboardButton("❌ Отмена", callback_data="cancel")
    ])

    reply_markup = InlineKeyboardMarkup(keyboard)

    # Считаем статистику
    present_count = sum(1 for attended in user_attendance.values() if attended)
    total_count = len(user_attendance)

    await query.edit_message_text(
        f"👥 <b>Ручная отметка посещаемости</b>\n\n"
        f"📊 Статистика: {present_count}/{total_count} присутствуют\n\n"
        "Нажмите на студента, чтобы изменить его статус:\n"
        "✅ - присутствовал\n"
        "❌ - отсутствовал",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    return MANUAL_MARK


async def handle_manual_marking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик ручной отметки"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Отметка посещаемости отменена.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    if query.data == "save_marks":
        # Сохраняем отметки в базу данных
        attendance_service = context.user_data['attendance_service']

        # Добавляем старосту как присутствующего
        manager_uuid = context.user_data.get('manager_uuid')
        if manager_uuid and manager_uuid not in context.user_data['user_attendance']:
            context.user_data['user_attendance'][manager_uuid] = True

        result = attendance_service.mark_group_attendance(
            context.user_data['group_uuid'],
            context.user_data['schedule_uuid'],
            context.user_data['week_number'],
            context.user_data['weekday'],
            context.user_data['pair_number'],
            context.user_data['user_attendance']
        )

        if result['success'] > 0:
            final_message = await query.edit_message_text(
                f"✅ Посещаемость успешно отмечена!\n"
                f"📊 Сохранено: {result['success']} отметок\n"
                f"❌ Ошибок: {result['failed']}"
            )
            # Оставляем только финальное сообщение
            context.user_data['final_message_id'] = final_message.message_id
            await MessageManager.cleanup_messages(update, context, keep_final=True)
        else:
            await query.edit_message_text("❌ Ошибка при сохранении отметок.")
            await MessageManager.cleanup_messages(update, context)

        return ConversationHandler.END

    if query.data.startswith("toggle_"):
        user_uuid = query.data.replace("toggle_", "")

        # Переключаем статус
        current_status = context.user_data['user_attendance'].get(
            user_uuid, False)
        context.user_data['user_attendance'][user_uuid] = not current_status

        # Обновляем клавиатуру
        return await show_manual_marking(update, context)

    return MANUAL_MARK


# В начало файла attendance.py добавляем:

# В функции start_geolocation_mode:

async def start_geolocation_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начинает режим отметки геолокацией"""
    query = update.callback_query

    # Создаем сессию
    session_id = SessionManager.create_geolocation_session(
        context.user_data['manager_chat_id'],
        context.user_data['group_uuid']
    )

    context.user_data['session_id'] = session_id
    context.user_data['attendance_start_time'] = datetime.now().isoformat()

    await query.edit_message_text(
        "📍 <b>Отметка геолокацией</b>\n\n"
        "Пожалуйста, отправьте свою геолокацию (📍 в меню вложений).\n"
        "Я сравню её с геолокациями студентов и автоматически отмечу посещаемость.\n\n"
        "После этого я запрошу геолокации у всех студентов группы.\n"
        "⏰ <i>Время на отметку: 30 минут</i>\n\n"
        "Для завершения досрочно отправьте /finish",
        parse_mode='HTML'
    )

    return GEOLOCATION_WAIT

# В функции handle_geolocation (для старосты):


async def handle_geolocation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик геолокации от старосты"""
    user = get_user(update.effective_chat.id)
    session_id = context.user_data.get('session_id')

    if not session_id:
        await update.message.reply_text("❌ Сессия не найдена.")
        return ConversationHandler.END

    session = SessionManager.get_session(session_id)
    if not session:
        await update.message.reply_text("❌ Сессия не найдена.")
        return ConversationHandler.END

    # Проверяем время
    created_at = datetime.fromisoformat(session.get('created_at'))
    if not is_within_time_limit(session.get('created_at')):
        await update.message.reply_text("⏰ Время отправки геолокации истекло (30 минут).")
        return await finish_geolocation_attendance(update, context)

    if not update.message or not update.message.location:
        await update.message.reply_text("Пожалуйста, отправьте геолокацию.")
        return GEOLOCATION_WAIT

    location = update.message.location

    # Сохраняем геолокацию старосты в сессии
    SessionManager.update_session(session_id, {
        'manager_location': {
            'latitude': location.latitude,
            'longitude': location.longitude,
            'timestamp': datetime.now().isoformat(),
            'user_uuid': user['uuid']
        }
    })

    # Отправляем запрос геолокации студентам
    notification_service = NotificationService(context.bot)

    result = await notification_service.send_to_group_users(
        group_uuid=context.user_data['group_uuid'],
        message="📍 <b>Отметка посещаемости геолокацией</b>\n\n"
        "Пожалуйста, отправьте свою текущую геолокацию для отметки посещаемости.\n"
        "⏰ <i>Время на отметку: 30 минут</i>\n\n"
        "Используйте кнопку 📍 в меню вложений.",
        parse_mode='HTML',
        exclude_chat_ids=[update.effective_chat.id]
    )

    await update.message.reply_text(
        f"✅ Ваша геолокация получена. Запрос отправлен студентам.\n"
        "⏰ Ждем ответов в течение 30 минут...\n\n"
        "Для завершения досрочно отправьте /finish\n"
        "Для отмены отправьте /cancel"
    )

    return GEOLOCATION_WAIT

# В функции finish_geolocation_attendance:


async def finish_geolocation_attendance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Завершает процесс геолокационной отметки"""
    session_id = context.user_data.get('session_id')

    if not session_id:
        await update.message.reply_text("❌ Сессия не найдена.")
        return ConversationHandler.END

    session = SessionManager.get_session(session_id)
    if not session or session.get('type') != 'geolocation':
        await update.message.reply_text("❌ Сессия не найдена.")
        return ConversationHandler.END

    if not session.get('manager_location'):
        await update.message.reply_text("❌ Ошибка: геолокация старосты не получена.")
        return ConversationHandler.END

    manager_location = session['manager_location']
    manager_lat = manager_location['latitude']
    manager_lon = manager_location['longitude']
    manager_uuid = manager_location['user_uuid']

    # Получаем всех User'ов группы (только авторизованных)
    all_users = list_users()
    group_users = [user for user in all_users
                   if user.get('group_uuid') == context.user_data['group_uuid']
                   and user.get('authorized')]

    # Создаем словарь для отметок
    user_attendance = {}

    # Староста всегда присутствует
    user_attendance[manager_uuid] = True

    student_locations = session.get('student_locations', {})

    for user in group_users:
        user_uuid = user['uuid']

        # Пропускаем старосту
        if user_uuid == manager_uuid:
            continue

        if user_uuid in student_locations:
            # Студент отправил геолокацию
            location_data = student_locations[user_uuid]
            student_lat = location_data['latitude']
            student_lon = location_data['longitude']

            # Проверяем расстояние (500 метров)
            distance = calculate_distance(
                manager_lat, manager_lon, student_lat, student_lon)

            if distance <= 500:
                user_attendance[user_uuid] = True  # Присутствовал
            else:
                user_attendance[user_uuid] = False  # Отсутствовал
        else:
            # Студент не отправил геолокацию
            user_attendance[user_uuid] = False

    # Отмечаем посещаемость в базе данных
    if 'schedule_uuid' in context.user_data:
        attendance_service = AttendanceService()

        result = attendance_service.mark_group_attendance(
            context.user_data['group_uuid'],
            context.user_data['schedule_uuid'],
            context.user_data.get(
                'week_number', datetime.now().isocalendar()[1]),
            context.user_data.get('weekday', datetime.now().isocalendar()[2]),
            1,  # По умолчанию первая пара
            user_attendance
        )

        # Отправляем результат старосте
        present_count = sum(
            1 for attended in user_attendance.values() if attended)
        total_count = len(user_attendance)

        await update.message.reply_text(
            f"✅ Отметка посещаемости геолокацией завершена.\n\n"
            f"📊 Результаты ({total_count} авторизованных пользователей):\n"
            f"• Присутствуют: {present_count}\n"
            f"• Отсутствуют: {total_count - present_count}\n\n"
            f"🎯 Староста отмечен автоматически."
        )
    else:
        await update.message.reply_text("✅ Отметка посещаемости геолокацией завершена.")

    # Удаляем сессию
    SessionManager.delete_session(session_id)

    return ConversationHandler.END


async def start_online_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начинает режим отметки онлайн"""
    query = update.callback_query

    # Создаем сессию
    session_id = SessionManager.create_online_session(
        context.user_data['manager_chat_id'],
        context.user_data['group_uuid']
    )

    context.user_data['session_id'] = session_id
    context.user_data['attendance_start_time'] = datetime.now().isoformat()

    await query.edit_message_text(
        "💻 <b>Отметка онлайн-посещаемости</b>\n\n"
        "Запрос на подтверждение онлайн-посещения отправлен всем студентам группы.\n"
        "Студенты должны отправить скриншот/фото рабочего стола.\n"
        "⏰ <i>Время на отметку: 30 минут</i>\n\n"
        "Я буду пересылать вам фото с кнопками подтверждения.\n\n"
        "Для завершения досрочно отправьте /finish",
        parse_mode='HTML'
    )

    # Отправляем запрос студентам
    notification_service = NotificationService(context.bot)

    result = await notification_service.send_to_group_users(
        group_uuid=context.user_data['group_uuid'],
        message="💻 <b>Подтверждение онлайн-посещения</b>\n\n"
        "Пожалуйста, отправьте скриншот/фото рабочего стола "
        "в качестве подтверждения вашего присутствия на онлайн-занятии.\n"
        "⏰ <i>Время на отметку: 30 минут</i>\n\n"
        "Староста проверит ваше фото и подтвердит присутствие.",
        parse_mode='HTML',
        exclude_chat_ids=[update.effective_chat.id]
    )

    return ONLINE_WAIT

# В функции handle_online_photo (для старосты - если он тоже отправляет фото):


async def handle_online_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик фото для онлайн-отметки (в состоянии ONLINE_WAIT)"""
    # Проверяем, является ли отправитель старостой
    user = get_user(update.effective_chat.id)

    if 'MANAGER' in user.get('roles', []):
        # Староста отправляет фото - это не нужно в онлайн-режиме
        await update.message.reply_text("❌ В онлайн-режиме староста не отправляет фото.")
        return ONLINE_WAIT

    session_id = context.user_data.get('session_id')

    if not session_id:
        await update.message.reply_text("❌ Сессия не найдена.")
        return ConversationHandler.END

    session = SessionManager.get_session(session_id)
    if not session:
        await update.message.reply_text("❌ Сессия не найдена.")
        return ConversationHandler.END

    # Проверяем время
    if not is_within_time_limit(session.get('created_at')):
        await update.message.reply_text("⏰ Время отправки фото истекло (30 минут).")
        return await finish_online_attendance(update, context)

    if not update.message or not update.message.photo:
        await update.message.reply_text("Пожалуйста, отправьте фото/скриншот.")
        return ONLINE_WAIT

    # Эта функция не должна выполняться для студентов
    # Студенты обрабатываются в отдельном обработчике student_attendance.py
    await update.message.reply_text("❌ Фото студентов обрабатываются автоматически.")
    return ONLINE_WAIT


async def handle_online_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик подтверждения онлайн-отметки"""
    query = update.callback_query
    await query.answer()

    session_id = context.user_data.get('session_id')

    if not session_id or session_id not in online_sessions:
        await query.edit_message_text("❌ Сессия отметки не найдена.")
        return ConversationHandler.END

    session = online_sessions[session_id]

    if query.data.startswith("confirm_online_"):
        user_uuid = query.data.replace("confirm_online_", "")
        session['confirmations'][user_uuid] = True
        context.user_data['online_confirmations'][user_uuid] = True

        await query.edit_message_caption(f"✅ Подтверждено")

    elif query.data.startswith("reject_online_"):
        user_uuid = query.data.replace("reject_online_", "")
        session['confirmations'][user_uuid] = False
        context.user_data['online_confirmations'][user_uuid] = False

        await query.edit_message_caption(f"❌ Отклонено")

    return ONLINE_WAIT


async def finish_online_attendance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Завершает процесс онлайн-отметки"""
    session_id = context.user_data.get('session_id')

    if not session_id:
        await update.message.reply_text("❌ Сессия не найдена.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    session = SessionManager.get_session(session_id)
    if not session or session.get('type') != 'online':
        await update.message.reply_text("❌ Сессия не найдена.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END

    print(f"📊 Завершение онлайн-сессии {session_id}")
    print(f"   Фото получены: {list(session.get('photos', {}).keys())}")
    print(f"   Подтверждения: {session.get('confirmations', {})}")

    # Получаем всех User'ов группы (только авторизованных)
    all_users = list_users()
    group_users = [user for user in all_users
                   if user.get('group_uuid') == context.user_data['group_uuid']
                   and user.get('authorized')]

    print(f"   Всего пользователей в группе: {len(group_users)}")

    # Создаем словарь для отметок
    user_attendance = {}

    # Староста всегда присутствует
    user_attendance[context.user_data['manager_uuid']] = True

    photos = session.get('photos', {})
    confirmations = session.get('confirmations', {})

    for user in group_users:
        user_uuid = user['uuid']

        # Пропускаем старосту
        if user_uuid == context.user_data['manager_uuid']:
            continue

        if user_uuid in confirmations:
            # Староста подтвердил/отклонил
            user_attendance[user_uuid] = confirmations[user_uuid]
            print(
                f"   {user.get('name')}: {'✅' if confirmations[user_uuid] else '❌'} (подтверждено старостой)")
        elif user_uuid in photos:
            # Студент отправил фото, но староста не подтвердил
            user_attendance[user_uuid] = False  # По умолчанию отсутствует
            print(
                f"   {user.get('name')}: ❌ (фото отправлено, но не подтверждено)")
        else:
            # Студент не отправил фото
            user_attendance[user_uuid] = False
            print(f"   {user.get('name')}: ❌ (фото не отправлено)")

    # Отмечаем посещаемость в базе данных
    if 'schedule_uuid' in context.user_data:
        attendance_service = AttendanceService()

        result = attendance_service.mark_group_attendance(
            context.user_data['group_uuid'],
            context.user_data['schedule_uuid'],
            context.user_data.get(
                'week_number', datetime.now().isocalendar()[1]),
            context.user_data.get('weekday', datetime.now().isocalendar()[2]),
            1,  # По умолчанию первая пара
            user_attendance
        )

        print(f"   Результат сохранения: {result}")

        # Отправляем результат старосте
        present_count = sum(
            1 for attended in user_attendance.values() if attended)
        total_count = len(user_attendance)

        final_message = await update.message.reply_text(
            f"✅ Онлайн-отметка завершена.\n\n"
            f"📊 Результаты ({total_count} авторизованных пользователей):\n"
            f"• Присутствуют: {present_count}\n"
            f"• Отсутствуют: {total_count - present_count}\n\n"
            f"🎯 Староста отмечен автоматически."
        )

        # Очищаем сессию
        SessionManager.delete_session(session_id)

        # Оставляем только финальное сообщение
        context.user_data['final_message_id'] = final_message.message_id
        await MessageManager.cleanup_messages(update, context, keep_final=True)
    else:
        await update.message.reply_text("✅ Онлайн-отметка завершена.")
        await MessageManager.cleanup_messages(update, context)

    return ConversationHandler.END


async def handle_finish_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /finish для досрочного завершения"""
    mode = context.user_data.get('mode', '')

    if mode == 'geolocation':
        return await finish_geolocation_attendance(update, context)
    elif mode == 'online':
        return await finish_online_attendance(update, context)
    else:
        await update.message.reply_text("❌ Команда /finish недоступна в текущем режиме.")
        await MessageManager.cleanup_messages(update, context)
        return ConversationHandler.END


async def cancel_attendance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена отметки посещаемости"""
    # Очищаем сессии если они есть
    session_id = context.user_data.get('session_id')
    if session_id:
        mode = context.user_data.get('mode', '')
        if mode == 'geolocation' and session_id in geolocation_sessions:
            del geolocation_sessions[session_id]
        elif mode == 'online' and session_id in online_sessions:
            del online_sessions[session_id]

    if update.callback_query:
        final_message = await update.callback_query.edit_message_text("❌ Отметка посещаемости отменена.")
        context.user_data['final_message_id'] = final_message.message_id
        await MessageManager.cleanup_messages(update, context, keep_final=True)
    else:
        final_message = await update.message.reply_text("❌ Отметка посещаемости отменена.")
        context.user_data['final_message_id'] = final_message.message_id
        await MessageManager.cleanup_messages(update, context, keep_final=True)

    return ConversationHandler.END

# Создаем обработчик с per_message=True
attendance_handler = ConversationHandler(
    entry_points=[CommandHandler('attendance', attendance_command)],
    states={
        SELECT_MODE: [
            CallbackQueryHandler(
                handle_mode_selection,
                pattern=r'^(mode_|cancel)'
            )
        ],
        SELECT_DAY: [
            CallbackQueryHandler(
                handle_day_selection,
                pattern=r'^(day_|cancel)'
            )
        ],
        SELECT_PAIR: [
            CallbackQueryHandler(
                handle_pair_selection,
                pattern=r'^(pair_|cancel)'
            )
        ],
        MANUAL_MARK: [
            CallbackQueryHandler(
                handle_manual_marking,
                pattern=r'^(toggle_|save_marks|cancel)'
            )
        ],
        GEOLOCATION_WAIT: [
            MessageHandler(filters.LOCATION, handle_geolocation),
            CommandHandler('finish', handle_finish_command),
            CommandHandler('cancel', cancel_attendance)
        ],
        ONLINE_WAIT: [
            MessageHandler(filters.PHOTO, handle_online_photo),
            CallbackQueryHandler(
                handle_online_confirmation,
                pattern=r'^(confirm_online_|reject_online_)'
            ),
            CommandHandler('finish', handle_finish_command),
            CommandHandler('cancel', cancel_attendance)
        ]
    },
    fallbacks=[
        CommandHandler('cancel', cancel_attendance),
        CommandHandler('finish', handle_finish_command),
        MessageHandler(filters.COMMAND, cancel_attendance)
    ],
    allow_reentry=True
)

handler = attendance_handler
