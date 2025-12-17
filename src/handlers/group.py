from telegram import Update, constants
from telegram.ext import (
    CommandHandler, ContextTypes
)
from src.db import get_group_by_chat_id, get_user, list_group_users
from src.utils.utilites import get_role_name
from src.decorators import auth_required


async def send_group_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    message_obj = update.message

    # Получаем информацию о пользователе и группе
    user = get_user(chat_id)
    group = get_group_by_chat_id(chat_id)

    if group is None:
        reply_text = (
            '❌ <b>Группа не найдена</b>\n\n'
            'Возможно, вы еще не привязаны к группе или произошла ошибка.\n\n'
            'Чтобы решить проблему:\n'
            '1. Отправьте команду /auth для обновления данных\n'
            '2. Выберите свою группу при авторизации\n'
            '3. Повторите команду /mygroup'
        )
        await message_obj.reply_text(reply_text, parse_mode='HTML')
        return

    all_group_users = list_group_users()
    group_users = [gu for gu in all_group_users if gu.get(
        'group_uuid') == group['uuid']]
    managers = []
    students = []

    for gu in group_users:
        if 'MANAGER' in gu.get('roles', []):
            managers.append(gu)
        else:
            students.append(gu)

    message_parts = []

    message_parts.append(f"🎓 <b>ИНФОРМАЦИЯ О ГРУППЕ</b>\n")
    message_parts.append("━" * 10 + "\n")

    # Основная информация о группе
    message_parts.append(f"🏫 <b>Название:</b> {group['name']}\n")
    message_parts.append("━" * 10 + "\n")

    # Статистика группы
    message_parts.append(f"📈 <b>СТАТИСТИКА</b>\n")
    message_parts.append(f"├ 👥 Всего студентов: <b>{len(group_users)}</b>\n")
    message_parts.append("━" * 10 + "\n")

    # Информация о текущем пользователе
    if user and user.get('group_uuid') == group['uuid']:
        user_roles = user.get('roles', [])
        role_names = [get_role_name(role) for role in user_roles]

        message_parts.append(f"👤 <b>ВАША ИНФОРМАЦИЯ</b>\n")
        message_parts.append(
            f"├ 🏷️ Имя: <b>{user.get('name', 'Не указано')}</b>\n")
        message_parts.append(f"├ 🎯 Роли: <i>{', '.join(role_names)}</i>\n")
        message_parts.append(
            f"├ 📧 Email: {user.get('email', 'Не указан')}\n")
        message_parts.append("━" * 10 + "\n")

    # Список старостов (если есть)
    if managers:
        message_parts.append(f"👑 <b>СТАРОСТА ГРУППЫ</b>\n")
        for i, manager in enumerate(managers[:5], 1):
            emoji = "⭐" if i == 1 else "🔸"
            message_parts.append(
                f"{emoji} {manager.get('name', 'Неизвестно')}\n")
        message_parts.append("━" * 10 + "\n")

    # Информация о расписании
    schedule_count = len(group.get('schedule_uuid', []))
    message_parts.append(f"📅 <b>РАСПИСАНИЕ</b>\n")
    if schedule_count > 0:
        message_parts.append(
            f"✅ Доступно: <b>{schedule_count}</b> расписаний\n")
        message_parts.append(f"🔍 Для просмотра: /schedule\n")
    else:
        message_parts.append(f"❌ Расписания не загружены\n")
    message_parts.append("━" * 10 + "\n")

    # Собираем полное сообщение
    full_message = ''.join(message_parts)
    await update.message.reply_text(full_message, parse_mode=constants.ParseMode.HTML)


@auth_required()
async def group_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /mygroup"""
    await send_group_info(update, context)

handler = CommandHandler('mygroup', group_command)