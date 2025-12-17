from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    CommandHandler, MessageHandler, ConversationHandler,
    filters, ContextTypes,
    CallbackQueryHandler,
)
from src.services import ScheduleService, AuthService
from src.parsers import PDFParser
from src.db import get_user

# Состояния диалога
SELECT_SCHEDULE = 1
VIEW_WEEK = 2
VIEW_DAY = 3


async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало команды /schedule - показывает меню выбора расписания"""
    # Используем AuthService.check_auth для проверки авторизации
    is_authenticated, user = AuthService.check_auth(update.effective_user.id)

    if not is_authenticated:
        await update.message.reply_text(
            "❌ Вы не авторизованы. Используйте /auth для входа в систему.\n"
            "Если у вас нет аккаунта, обратитесь к администратору."
        )
        return ConversationHandler.END

    if not user.get('group_uuid'):
        await update.message.reply_text(
            "❌ Вы не привязаны к группе. Используйте /auth для обновления данных авторизации."
        )
        return ConversationHandler.END

    service = ScheduleService()

    # Получаем все расписания группы
    group_uuid = user['group_uuid']
    schedules = service.get_group_schedules(group_uuid)

    if not schedules:
        await update.message.reply_text(
            "❌ У вашей группы нет расписаний.\n"
            "Попробуйте позже или обратитесь к администратору.\n\n"
            "Для обновления расписаний используйте /update_schedules"
        )
        return ConversationHandler.END

    # Создаем клавиатуру для выбора расписания
    keyboard = []
    for schedule in schedules:
        # Формируем текст для кнопки
        add_info = f" ({schedule['group_name_add']})" if schedule['group_name_add'] else ""
        button_text = f"{schedule['group_name']}{add_info}"

        # Создаем callback_data в формате: select_schedule_{uuid}
        callback_data = f"select_schedule_{schedule['uuid']}"
        keyboard.append([InlineKeyboardButton(
            button_text, callback_data=callback_data)])

    # Добавляем кнопку отмены
    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel")])

    reply_markup = InlineKeyboardMarkup(keyboard)

    # Отправляем сообщение
    if update.callback_query:
        await update.callback_query.edit_message_text(
            "📅 Выберите расписание:",
            reply_markup=reply_markup
        )
    else:
        await update.message.reply_text(
            "📅 Выберите расписание:",
            reply_markup=reply_markup
        )

    return SELECT_SCHEDULE


async def handle_schedule_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик выбора расписания"""
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Выбор расписания отменен.")
        return ConversationHandler.END

    # Извлекаем UUID расписания из callback_data
    if query.data.startswith("select_schedule_"):
        schedule_uuid = query.data.replace("select_schedule_", "")
        context.user_data['selected_schedule_uuid'] = schedule_uuid

        # Получаем сервис для работы с расписанием
        service = ScheduleService()
        schedule_service = service.get_schedule_service(schedule_uuid)

        if not schedule_service:
            await query.edit_message_text("❌ Ошибка: расписание не найдено.")
            return ConversationHandler.END

        # Сохраняем сервис в context
        context.user_data['schedule_service'] = schedule_service

        # Показываем расписание на текущую неделю
        await show_week_schedule(update, context, week_offset=0)

        return VIEW_WEEK

    return SELECT_SCHEDULE


async def show_week_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE, week_offset: int = 0):
    """Показывает расписание на неделю"""
    query = update.callback_query
    schedule_service = context.user_data.get('schedule_service')

    if not schedule_service:
        await query.edit_message_text("❌ Ошибка: сервис расписания не найден.")
        return ConversationHandler.END

    # Получаем расписание на неделю
    week_schedule = schedule_service.get_week_schedule(week_offset)

    # Сохраняем текущее смещение недели
    context.user_data['current_week_offset'] = week_offset

    # Форматируем сообщение
    message_text = format_week_schedule(
        week_schedule, schedule_service.group_name, schedule_service.group_name_add)

    # Создаем клавиатуру для навигации
    keyboard = create_week_navigation_keyboard(week_schedule, week_offset)

    reply_markup = InlineKeyboardMarkup(keyboard)

    if query:
        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')
    else:
        await update.message.reply_text(message_text, reply_markup=reply_markup, parse_mode='HTML')


async def handle_week_navigation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик навигации по неделям"""
    query = update.callback_query
    await query.answer()

    current_week_offset = context.user_data.get('current_week_offset', 0)

    if query.data == "week_prev":
        # Переход на предыдущую неделю
        await show_week_schedule(update, context, week_offset=current_week_offset - 1)

    elif query.data == "week_next":
        # Переход на следующую неделю
        await show_week_schedule(update, context, week_offset=current_week_offset + 1)

    elif query.data.startswith("day_"):
        # Выбор дня
        day_index = int(query.data.replace("day_", ""))
        await show_day_schedule(update, context, day_index)

        return VIEW_DAY

    elif query.data == "back_to_schedules":
        # Возврат к выбору расписания
        return await schedule_command(update, context)

    return VIEW_WEEK


async def show_day_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE, day_index: int):
    """Показывает расписание на конкретный день"""
    query = update.callback_query
    await query.answer()

    schedule_service = context.user_data.get('schedule_service')
    current_week_offset = context.user_data.get('current_week_offset', 0)

    if not schedule_service:
        await query.edit_message_text("❌ Ошибка: сервис расписания не найден.")
        return ConversationHandler.END

    # Получаем расписание на неделю
    week_schedule = schedule_service.get_week_schedule(current_week_offset)

    if 0 <= day_index < len(week_schedule['days']):
        day_schedule = week_schedule['days'][day_index]

        # Форматируем сообщение
        message_text = format_day_schedule(
            day_schedule, schedule_service.group_name, schedule_service.group_name_add)

        # Создаем клавиатуру с кнопкой "Назад"
        keyboard = [
            [InlineKeyboardButton("⬅️ Назад к неделе",
                                  callback_data="back_to_week")],
            [InlineKeyboardButton(
                "📅 Выбрать другое расписание", callback_data="back_to_schedules")]
        ]

        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    return VIEW_DAY


async def handle_day_navigation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик навигации по дням"""
    query = update.callback_query
    await query.answer()

    if query.data == "back_to_week":
        # Возврат к просмотру недели
        current_week_offset = context.user_data.get('current_week_offset', 0)
        await show_week_schedule(update, context, week_offset=current_week_offset)
        return VIEW_WEEK

    elif query.data == "back_to_schedules":
        # Возврат к выбору расписания
        return await schedule_command(update, context)

    return VIEW_DAY


async def cancel_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена просмотра расписания"""
    query = update.callback_query
    if query:
        await query.edit_message_text("❌ Просмотр расписания отменен.")
    else:
        await update.message.reply_text("❌ Просмотр расписания отменен.")

    return ConversationHandler.END


def format_week_schedule(week_schedule, group_name, group_name_add) -> str:
    """Форматирует расписание на неделю для отображения"""
    week_info = week_schedule['week_info']

    # Заголовок
    add_info = f" ({group_name_add})" if group_name_add else ""
    title = f"<b>📅 Расписание {group_name}{add_info}</b>\n"

    # Информация о неделе
    start_date = datetime.fromisoformat(
        week_info['start_date']).strftime('%d.%m.%Y')
    end_date = datetime.fromisoformat(
        week_info['end_date']).strftime('%d.%m.%Y')
    week_info_text = f"📆 Неделя {week_info['week_number']} ({start_date} - {end_date})\n\n"

    # Дни недели
    days_text = ""
    for day in week_schedule['days']:
        date_obj = datetime.fromisoformat(day['date'])
        day_name = get_weekday_name(day['weekday'])
        date_str = date_obj.strftime('%d.%m')

        # Проверяем, сегодня ли это день
        today = datetime.now().date()
        is_today = date_obj.date() == today

        # Эмодзи для сегодняшнего дня
        day_emoji = "📍 " if is_today else ""

        # Количество пар
        pairs_count = len(day['pairs'])
        pairs_text = f" ({pairs_count} пар)" if pairs_count > 0 else " (нет пар)"

        days_text += f"{day_emoji}<b>{day_name} {date_str}</b>{pairs_text}\n"

    return title + week_info_text + days_text


def format_day_schedule(day_schedule, group_name, group_name_add) -> str:
    """Форматирует расписание на день для отображения"""
    date_obj = datetime.fromisoformat(day_schedule['date'])
    day_name = get_weekday_name(day_schedule['weekday'])
    date_str = date_obj.strftime('%d.%m.%Y')

    # Заголовок
    add_info = f" ({group_name_add})" if group_name_add else ""
    title = f"<b>📅 Расписание {group_name}{add_info}</b>\n"
    date_title = f"<b>{day_name}, {date_str}</b>\n\n"

    # Пары
    if not day_schedule['pairs']:
        pairs_text = "🎉 Выходной! Пар нет.\n"
    else:
        pairs_text = ""
        for pair in day_schedule['pairs']:
            # Время
            time_from = datetime.fromisoformat(
                pair['timeFrom']).strftime('%H:%M')
            time_to = datetime.fromisoformat(pair['timeTo']).strftime('%H:%M')

            # Тип занятия
            type_emoji = {
                'LECTURE': '📚',
                'SEMINAR': '📝',
                'LAB': '🔬',
                'OTHER': '📖'
            }.get(pair['type'], '📖')

            subgroup_name = {
                'A': 'А',
                'B': 'Б'
            }

            # Корпус
            building_text = ""
            if pair['building'] != 'ONLINE':
                building_text = f"🏛️ {pair['classroom']}" if pair[
                    'classroom'] else "🏛️ (ауд. не указана)"
            else:
                building_text = "🌐 Онлайн"

            # Подгруппа
            subgroup_text = ""
            if pair['subgroup'] != 'ALL':
                subgroup_text = f" | 🎯 Подгруппа {subgroup_name[pair['subgroup']]}"

            # Преподаватель
            professor_text = f"👨‍🏫 {pair['professor']}" if pair['professor'] else ""

            pairs_text += (
                f"⏰ <b>{time_from}-{time_to}</b> ({pair['pair_number']} пара)\n"
                f"{type_emoji} {pair['name']}\n"
                f"{building_text}{subgroup_text}\n"
            )

            if professor_text:
                pairs_text += f"{professor_text}\n"

            pairs_text += "─" * 30 + "\n"

    return title + date_title + pairs_text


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


def create_week_navigation_keyboard(week_schedule, current_week_offset: int = 0) -> list:
    """Создает клавиатуру для навигации по неделям и дням"""
    week_info = week_schedule['week_info']
    keyboard = []

    # Кнопки навигации по неделям
    nav_buttons = []

    if week_info['can_go_backward']:
        nav_buttons.append(InlineKeyboardButton(
            "⬅️ Пред. неделя", callback_data="week_prev"))

    nav_buttons.append(InlineKeyboardButton(
        "📅 Другое расписание", callback_data="back_to_schedules"))

    if week_info['can_go_forward']:
        nav_buttons.append(InlineKeyboardButton(
            "След. неделя ➡️", callback_data="week_next"))

    if nav_buttons:
        keyboard.append(nav_buttons)

    # Кнопки дней недели
    today = datetime.now().date()
    for i, day in enumerate(week_schedule['days']):
        date_obj = datetime.fromisoformat(day['date'])
        day_name = get_weekday_name(day['weekday'])[:3]  # Короткое название
        date_str = date_obj.strftime('%d.%m')

        # Проверяем, сегодня ли это день
        is_today = date_obj.date() == today
        day_emoji = "📍" if is_today else ""

        # Количество пар
        pairs_count = len(day['pairs'])
        pairs_emoji = "📚" if pairs_count > 0 else "🎉"

        button_text = f"{day_emoji} {day_name} {date_str} {pairs_emoji}"
        callback_data = f"day_{i}"

        # Добавляем кнопку дня
        keyboard.append([InlineKeyboardButton(
            button_text, callback_data=callback_data)])

    return keyboard


# Создаем обработчики
schedule_handler = ConversationHandler(
    entry_points=[CommandHandler('schedule', schedule_command)],
    states={
        SELECT_SCHEDULE: [
            CallbackQueryHandler(
                handle_schedule_selection,
                pattern='^(select_schedule_|cancel)'
            )
        ],
        VIEW_WEEK: [
            CallbackQueryHandler(
                handle_week_navigation,
                pattern='^(week_prev|week_next|day_|back_to_schedules)'
            )
        ],
        VIEW_DAY: [
            CallbackQueryHandler(
                handle_day_navigation,
                pattern='^(back_to_week|back_to_schedules)'
            )
        ]
    },
    fallbacks=[
        CommandHandler('cancel', cancel_schedule),
        CallbackQueryHandler(cancel_schedule, pattern='^cancel$')
    ],
    allow_reentry=True
)

# Экспортируем обработчик
handler = schedule_handler
