import logging
import sys
import traceback
import os
from telegram import Update
from telegram.ext import ApplicationBuilder
from src.config import TOKEN
from src.handlers import start, auth, schedule, group, update, notify, attendance, student_attendance, report
from src.db import init_database
from src.managers import SessionManager


def error_handler(_: Update, context):
    logging.error("Exception:", exc_info=context.error)
    traceback.print_exception(
        type(context.error), context.error, context.error.__traceback__, file=sys.stderr)
    os._exit(1)


def cleanup_sessions():
    """Очищает старые сессии"""
    try:
        cleaned = SessionManager.cleanup_old_sessions(
            1)  # Очищаем старше 1 часа
        print(f"[SYSTEM] Очищено {cleaned} старых сессий")
    except Exception as e:
        print(f"[SYSTEM] Ошибка при очистке сессий: {e}")


def main():
    cleanup_sessions()
    # ===== DATABASE =====
    init_database()

    # ===== APP =====
    app = ApplicationBuilder().token(TOKEN).build()

    # ===== HANDLERS =====
    app.add_handler(start.handler)
    app.add_handler(update.update_handler)
    app.add_handler(schedule.handler)
    app.add_handler(group.handler)
    app.add_handler(notify.handler)
    # Обработчики для студентов (вне ConversationHandler)
    app.add_handler(student_attendance.student_geolocation_handler)
    app.add_handler(student_attendance.student_photo_handler)
    app.add_handler(student_attendance.online_confirmation_handler)

    # Обработчик посещаемости для старост (ConversationHandler)
    app.add_handler(attendance.handler)
    app.add_handler(auth.auth_conversation_handler)

    # Обработчик для отчетов
    app.add_handlers([
        report.handler,
        report.handler_cancel,
        report.handler_period,
        report.handler_student,
        report.handler_type,
        # report.handler_month
    ])

    # ===== ERRORS =====
    app.add_error_handler(error_handler)
    print("[SYSTEM] Grovie запущен!")

    try:
        # ===== ЗАПУСК =====
        app.run_polling()
    except KeyboardInterrupt:
        print("\n[SYSTEM] Бот остановлен пользователем")
    except Exception as e:
        print(f"[SYSTEM] Критическая ошибка: {e}")
    finally:
        # ===== ОЧИСТКА ПРИ ВЫХОДЕ =====
        cleanup_sessions()


if __name__ == "__main__":
    main()
