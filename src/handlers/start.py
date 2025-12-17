from telegram import Update, constants
from telegram.ext import CommandHandler, ContextTypes
from src.db import add_user
from src.services import AuthService


async def start(update: Update, _: ContextTypes.DEFAULT_TYPE):
    auth, user = AuthService.check_auth(update.effective_chat.id)
    
    # Если пользователь не найден в базе - создаем нового
    if user is None:
        user = add_user(update.effective_chat.id, update.effective_user.username)

    if not auth:
        await update.message.reply_text(
            'Здравствуйте! Я Grovie - твой виртуальный помощник в МГТУ "СТАНКИН" ✨\n'
            'Чтобы начать полноценно пользоваться мной, войди в систему при помощи логин и пароль от ЭОС\n'
            'Вводи команду /auth и я начну помогать тебе!'
        )
    else:
        # Проверяем права пользователя для отображения команд
        user_roles = user.get('roles', [])
        
        # Базовые команды для всех авторизованных
        commands_text = (
            '/mygroup - посмотреть информацию о своей группе\n'
            '/schedule - посмотреть расписание своей группы\n'
        )
        
        # Команды для менеджеров и преподавателей
        if any(role in ['MANAGER', 'PROFESSOR', 'ADMIN'] for role in user_roles):
            commands_text += '/notify - отправить уведомление\n'
            commands_text += '/attendance - отметить посещаемость\n'
            commands_text += '/report - получить отчет о посещаемости студент(-а/-ов)\n'
        
        # Команды только для админов
        if 'ADMIN' in user_roles:
            commands_text += (
                '\n<b>⚙️ Административные команды:</b>\n'
                '/update - полное обновление данных\n'
            )
        
        await update.message.reply_text(
            f'👋 Здравствуйте, <b>{user["name"]}</b>!\n'
            f'Я Grovie - твой виртуальный помощник в МГТУ "СТАНКИН" ✨\n\n'
            f'<b>📋 Доступные команды:</b>\n'
            f'{commands_text}\n\n'
            f'<i>Выберите команду для продолжения...</i>',
            parse_mode=constants.ParseMode.HTML
        )

handler = CommandHandler('start', start)