from functools import wraps
from typing import Callable, List, Optional
from telegram import Update
from telegram.ext import ContextTypes
from src.db import get_user
from src.db.models import Role
from src.utils.utilites import format_roles, has_required_roles


def auth_required(required_roles: Optional[List[Role]] = None):
    """
    Декоратор для проверки авторизации и прав доступа

    Args:
        required_roles: Список необходимых ролей. Если None - доступ для всех авторизованных
    """
    def decorator(handler: Callable):
        @wraps(handler)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            chat_id = update.effective_chat.id
            user = get_user(chat_id)

            # 1. Проверка существования пользователя
            if not user:
                await update.message.reply_text(
                    "❌ Вы не зарегистрированы в системе. Используйте /start для начала работы."
                )
                return

            # 2. Проверка авторизации
            if not user["authorized"]:
                await update.message.reply_text(
                    "🔒 К сожалению, я не могу этого сделать, так как Вы не авторизованы!\n"
                    "Отправьте команду /auth для входа в систему."
                )
                return

            # 3. Проверка ролей (если указаны)
            if required_roles and not has_required_roles(user.get('roles', []), required_roles):
                user_roles_formatted = format_roles(user.get('roles', []))
                required_roles_formatted = format_roles(required_roles)

                await update.message.reply_text(
                    f"🚫 <b>Недостаточно прав!</b>\n\n"
                    f"<b>Ваши роли:</b> {user_roles_formatted}\n"
                    f"<b>Требуемые роли:</b> {required_roles_formatted}\n\n"
                    f"Обратитесь к администратору для получения необходимых прав.",
                    parse_mode='HTML'
                )
                return

            # 4. Все проверки пройдены - вызываем обработчик
            return await handler(update, context, *args, **kwargs)

        return wrapper
    return decorator


# Альтернативный декоратор для команд, где авторизация не обязательна
def role_required(required_roles: List[Role]):
    """
    Декоратор только для проверки ролей (без проверки авторизации)
    Полезен для команд, доступных неавторизованным пользователям с определенными правами
    """
    def decorator(handler: Callable):
        @wraps(handler)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            chat_id = update.effective_chat.id
            user = get_user(chat_id)

            if not user:
                await update.message.reply_text(
                    "❌ Вы не зарегистрированы в системе. Используйте /start для начала работы."
                )
                return

            if not has_required_roles(user.get('roles', []), required_roles):
                user_roles_formatted = format_roles(user.get('roles', []))
                required_roles_formatted = format_roles(required_roles)

                await update.message.reply_text(
                    f"🚫 <b>Недостаточно прав!</b>\n\n"
                    f"<b>Ваши роли:</b> {user_roles_formatted}\n"
                    f"<b>Требуемые роли:</b> {required_roles_formatted}",
                    parse_mode='HTML'
                )
                return

            return await handler(update, context, *args, **kwargs)

        return wrapper
    return decorator
