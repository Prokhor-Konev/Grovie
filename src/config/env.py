import os
from typing import List
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv('TOKEN')
if not TOKEN:
    raise ValueError("TOKEN не установлен в .env файле")

# Получаем список администраторов из переменной окружения


def get_admin_chats() -> List[int]:
    """Получает список chat_id администраторов из переменной окружения"""
    admin_chats_str = os.getenv('ADMIN_CHATS', '')
    if not admin_chats_str:
        return []
    try:
        # Ожидаем формат: "123456789,987654321,555555555"
        admin_chats = [int(chat_id.strip())
                       for chat_id in admin_chats_str.split(',') if chat_id.strip()]
        return admin_chats
    except ValueError:
        print(f"⚠️ Ошибка парсинга ADMIN_CHATS: {admin_chats_str}")
        return []


ADMIN_CHATS = get_admin_chats()

# Константы для статусов обновления


class UpdateStatus:
    START = "🔄 Начинаю процесс обновления..."
    DOWNLOAD_GROUPS = "📥 Загружаю списки групп..."
    PARSE_GROUPS = "🔍 Парсинг групп..."
    GROUPS_DONE = "✅ Группы обработаны"
    DOWNLOAD_SCHEDULES = "📥 Загружаю расписания..."
    SCHEDULES_DOWNLOADED = "✅ Расписания загружены"
    CLEANUP_SCHEDULES = "🧹 Очистка старых расписаний..."
    PARSE_SCHEDULES = "🔍 Парсинг расписаний..."
    SCHEDULES_PARSED = "✅ Расписания обработаны"
    MARK_UNAUTHORIZED = "🔐 Сброс авторизации пользователей..."
    COMPLETE = "✨ Обновление завершено!"
    ERROR = "❌ Ошибка при обновлении"
