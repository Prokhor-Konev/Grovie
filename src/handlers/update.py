import asyncio
from datetime import datetime
from telegram import Update
from telegram.ext import (
    CommandHandler, ContextTypes
)
from telegram.constants import ParseMode
from src.services import GroupService, ScheduleService, AttendanceService
from src.db import mark_all_users_unauthorized, list_groups
from src.decorators import role_required
from src.config import UpdateStatus
import traceback


class UpdateProgressTracker:
    """Класс для отслеживания и отображения прогресса обновления"""

    def __init__(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self.update = update
        self.context = context
        self.messages_to_delete = []
        self.start_time = datetime.now()
        self.status_message = None

    async def send_status(self, text: str, is_final: bool = False) -> None:
        """Отправляет или обновляет сообщение о статусе"""
        try:
            emoji = "⏳" if not is_final else "✅"
            timestamp = datetime.now().strftime("%H:%M:%S")

            formatted_text = (
                f"{emoji} <b>{text}</b>\n"
                f"<i>🕐 {timestamp}</i>"
            )

            if self.status_message and not is_final:
                # Обновляем существующее сообщение
                await self.status_message.edit_text(formatted_text, parse_mode=ParseMode.HTML)
            else:
                # Отправляем новое сообщение
                if self.status_message:
                    self.messages_to_delete.append(self.status_message)

                self.status_message = await self.update.message.reply_text(
                    formatted_text,
                    parse_mode=ParseMode.HTML
                )

                if is_final:
                    self.messages_to_delete.append(self.status_message)

            # Небольшая задержка для лучшей визуализации
            if not is_final:
                await asyncio.sleep(0.5)

        except Exception as e:
            print(f"Ошибка при отправке статуса: {e}")

    async def send_progress_bar(self, current: int, total: int, label: str = "Прогресс") -> None:
        """Отправляет прогресс-бар"""
        try:
            percentage = (current / total) * 100 if total > 0 else 0
            bar_length = 20
            filled_length = int(bar_length * current // total)
            bar = '█' * filled_length + '░' * (bar_length - filled_length)

            progress_text = (
                f"📊 <b>{label}</b>\n"
                f"`[{bar}]` {current}/{total} ({percentage:.1f}%)\n"
            )

            await self.send_status(progress_text)

        except Exception as e:
            print(f"Ошибка при отправке прогресс-бара: {e}")

    async def send_error(self, error: Exception) -> None:
        """Отправляет сообщение об ошибке"""
        error_text = (
            f"❌ <b>Ошибка при обновлении</b>\n\n"
            f"{str(error)[:200]}\n\n"
        )

        await self.send_status(error_text, is_final=True)

    async def cleanup(self) -> None:
        """Очищает промежуточные сообщения"""
        try:
            if len(self.messages_to_delete) > 0:
                # Оставляем только последнее сообщение
                await self.update.effective_chat.delete_messages(
                    [msg.id for msg in self.messages_to_delete[:-1]]
                )
                self.messages_to_delete = []
        except Exception as e:
            print(f"Ошибка при очистке сообщений: {e}")


@role_required(required_roles=['ADMIN'])
async def update_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Команда для ручного обновления данных
    Доступна только пользователям с ролью ADMIN
    """

    tracker = UpdateProgressTracker(update, context)

    try:
        # Шаг 1: Начало процесса
        await tracker.send_status(UpdateStatus.START)

        # Шаг 2: Загрузка групп
        await tracker.send_status(UpdateStatus.DOWNLOAD_GROUPS)
        group_service = GroupService()
        download_result = group_service.download()

        if 'error' in download_result:
            raise Exception(
                f"Ошибка загрузки групп: {download_result['error']}")

        # Шаг 3: Парсинг групп
        await tracker.send_status(UpdateStatus.PARSE_GROUPS)
        group_service.parse()
        await tracker.send_status(UpdateStatus.GROUPS_DONE)

        # Шаг 4: Загрузка расписаний
        await tracker.send_status(UpdateStatus.DOWNLOAD_SCHEDULES)
        schedule_service = ScheduleService()
        schedule_result = schedule_service.download()

        if 'error' in schedule_result:
            raise Exception(
                f"Ошибка загрузки расписаний: {schedule_result['error']}")

        # Показываем прогресс загрузки
        if 'downloaded' in schedule_result and 'folders' in schedule_result:
            await tracker.send_progress_bar(
                schedule_result['downloaded'],
                schedule_result['folders'],
                "Загрузка расписаний"
            )

        await tracker.send_status(UpdateStatus.SCHEDULES_DOWNLOADED)

        # Шаг 5: Очистка старых расписаний
        await tracker.send_status(UpdateStatus.CLEANUP_SCHEDULES)
        deleted_count = schedule_service.cleanup_old_schedules()
        if deleted_count > 0:
            await tracker.send_status(f"🧹 Удалено {deleted_count} старых расписаний")

        # Шаг 6: Парсинг расписаний
        await tracker.send_status(UpdateStatus.PARSE_SCHEDULES)
        parsed_schedules = schedule_service.parse_all_schedules()

        # Показываем прогресс парсинга
        await tracker.send_progress_bar(
            len(parsed_schedules),
            50,  # Примерное максимальное количество
            "Парсинг расписаний"
        )

        await tracker.send_status(UpdateStatus.SCHEDULES_PARSED)

        # Шаг 7: Отметка посещаемости
        await tracker.send_status("📊 Обновление дней посещаемости...")
        attendance_service = AttendanceService()

        # Обновляем посещаемость для всех групп
        groups = list_groups()
        total_attendance_added = 0
        for group in groups:
            added = attendance_service.update_attendance_on_schedule_change(
                group['uuid'])
            total_attendance_added += added

        if total_attendance_added > 0:
            await tracker.send_status(f"✅ Добавлено {total_attendance_added} дней посещаемости")

        # Шаг 8: Сброс авторизации
        await tracker.send_status(UpdateStatus.MARK_UNAUTHORIZED)
        mark_all_users_unauthorized()

        # Шаг 9: Завершение
        total_time = (datetime.now() - tracker.start_time).total_seconds()

        completion_text = (
            f"✨ <b>Обновление успешно завершено!</b>\n\n"
            f"📊 <b>Статистика:</b>\n"
            f"• ⏱️ Время выполнения: {total_time:.1f} сек\n"
            f"• 📂 Загружено расписаний: {schedule_result.get('downloaded', 0)}\n"
            f"• 🧹 Удалено старых: {deleted_count}\n"
            f"• 📅 Распарсено: {len(parsed_schedules)}\n\n"
            f"🔐 <b>Важное!</b>\n"
            f"Все пользователи теперь должны повторно авторизоваться.\n"
            f"Пожалуйста, отправьте команду /auth для входа в систему.\n\n"
        )

        await tracker.send_status(completion_text, is_final=True)

    except Exception as e:
        await tracker.send_error(e)
        print(f"Ошибка в update_command: {traceback.format_exc()}")

        # Отправляем дополнительное сообщение об ошибке
        error_instruction = await update.message.reply_text(
            "⚠️ <b>Обновление завершилось с ошибкой</b>\n\n"
            "Пожалуйста, проверьте логи и попробуйте еще раз.\n"
            "Пользователям пока не нужно переавторизовываться.",
            parse_mode=ParseMode.HTML
        )
        tracker.messages_to_delete.append(error_instruction)

    finally:
        # Очищаем промежуточные сообщения
        await asyncio.sleep(3)  # Даем время прочитать последние сообщения
        await tracker.cleanup()

# Регистрируем обработчики
update_handler = CommandHandler('update', update_command)
