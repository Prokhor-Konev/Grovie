from telegram import (
    Update,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from telegram.ext import (
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler
)
from src.services import build_report, get_students_of_group
from src.db import db
from src.utils import generate_xlsx
import os


def cancel_btn():
    return [InlineKeyboardButton("❌ Отмена", callback_data="report:cancel")]


async def cleanup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    for mid in context.user_data.get("msgs", []):
        try:
            await context.bot.delete_message(chat_id, mid)
        except:
            pass
    context.user_data.clear()


async def track(context, msg):
    context.user_data.setdefault("msgs", []).append(msg.message_id)


# /report
async def report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [
        [InlineKeyboardButton("📊 Отчет по студенту",
                              callback_data="report:type:student")],
        [InlineKeyboardButton("👥 Отчет по группе",
                              callback_data="report:type:group")],
        cancel_btn()
    ]
    msg = await update.message.reply_text(
        "Выберите тип отчета:",
        reply_markup=InlineKeyboardMarkup(kb)
    )
    await track(context, msg)
    await track(context, update.message)


async def report_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    rtype = q.data.split(":")[2]
    context.user_data["rtype"] = rtype

    if rtype == "group":
        await show_period(q)
        return

    group = db.get_group_by_chat_id(q.from_user.id)
    students = get_students_of_group(group)

    kb = [
        [InlineKeyboardButton(
            s.get("name") or s.get("username") or "—",
            callback_data=f"report:student:{s['uuid']}"
        )]
        for s in students
    ]
    kb.append(cancel_btn())

    await q.edit_message_text(
        "Выберите студента:",
        reply_markup=InlineKeyboardMarkup(kb)
    )


async def report_student(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    context.user_data["student_uuid"] = q.data.split(":")[2]
    await show_period(q)


async def show_period(q):
    kb = [
        [InlineKeyboardButton(
            "За неделю", callback_data="report:period:week")],
        [InlineKeyboardButton(
            "За месяц", callback_data="report:period:month")],
        [InlineKeyboardButton(
            "За семестр", callback_data="report:period:semester")],
        cancel_btn()
    ]
    await q.edit_message_text(
        "Выберите период:",
        reply_markup=InlineKeyboardMarkup(kb)
    )


async def report_period(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    await q.message.delete()
    status = await q.message.chat.send_message("Генерирую отчет...")
    await q.message.chat.send_chat_action("upload_document")

    report = build_report(
        chat_id=q.from_user.id,
        report_type=context.user_data["rtype"],
        period=q.data.split(":")[2],
        student_uuid=context.user_data.get("student_uuid")
    )

    path = generate_xlsx(report)

    await q.message.chat.send_document(document=open(path, "rb"), filename=f'Отчёт_о_посещениях.xlsx')
    await status.delete()
    os.remove(path)
    await cleanup(update, context)


async def report_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("Отменено")
    await cleanup(update, context)

handler = CommandHandler("report", report_command)
handler_type = CallbackQueryHandler(report_type, pattern="^report:type")
handler_student = CallbackQueryHandler(
    report_student, pattern="^report:student")
handler_period = CallbackQueryHandler(report_period, pattern="^report:period")
handler_cancel = CallbackQueryHandler(report_cancel, pattern="^report:cancel")


# from telegram import (
#     Update,
#     CallbackQuery,
#     InlineKeyboardMarkup,
#     InlineKeyboardButton,
# )
# from telegram.ext import (
#     ContextTypes,
#     CommandHandler,
#     CallbackQueryHandler
# )
# from datetime import date
# import calendar
# import os

# from src.services import build_report, get_students_of_group
# from src.db import db
# from src.utils import generate_xlsx


# # =========================
# # ВСПОМОГАТЕЛЬНОЕ
# # =========================

# def cancel_btn():
#     return [InlineKeyboardButton("Отмена", callback_data="report:cancel")]


# async def cleanup(update: Update | CallbackQuery, context: ContextTypes.DEFAULT_TYPE):
#     if isinstance(update, Update):
#         chat_id = update.effective_chat.id
#     else:
#         chat_id = update.message.chat.id
#     for mid in context.user_data.get("msgs", []):
#         try:
#             await context.bot.delete_message(chat_id, mid)
#         except Exception:
#             pass
#     context.user_data.clear()


# async def track(context: ContextTypes.DEFAULT_TYPE, msg):
#     context.user_data.setdefault("msgs", []).append(msg.message_id)


# # =========================
# # /report
# # =========================

# async def report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     kb = [
#         [InlineKeyboardButton("Отчет по студенту",
#                               callback_data="report:type:student")],
#         [InlineKeyboardButton(
#             "Отчет по группе", callback_data="report:type:group")],
#         cancel_btn()
#     ]
#     msg = await update.message.reply_text(
#         "Выберите тип отчета:",
#         reply_markup=InlineKeyboardMarkup(kb)
#     )
#     await track(context, msg)


# # =========================
# # ТИП ОТЧЕТА
# # =========================

# async def report_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     q = update.callback_query
#     await q.answer()

#     rtype = q.data.split(":")[2]
#     context.user_data["rtype"] = rtype

#     # Отчет по группе → сразу период
#     if rtype == "group":
#         await show_period(q)
#         return

#     # Отчет по студенту → выбор студента
#     group = db.get_group_by_chat_id(q.from_user.id)
#     students = get_students_of_group(group)
#     students.sort(key=lambda s: (s.get("name") or s.get("username") or ""))

#     kb = [
#         [InlineKeyboardButton(
#             f"{i+1}. {s.get('name') or s.get('username') or '—'}",
#             callback_data=f"report:student:{s['uuid']}"
#         )]
#         for i, s in enumerate(students)
#     ]
#     kb.append(cancel_btn())

#     await q.edit_message_text(
#         "Выберите студента:",
#         reply_markup=InlineKeyboardMarkup(kb)
#     )


# async def report_student(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     q = update.callback_query
#     await q.answer()

#     context.user_data["student_uuid"] = q.data.split(":")[2]
#     await show_period(q)


# # =========================
# # ВЫБОР ПЕРИОДА
# # =========================

# async def show_period(q):
#     kb = [
#         [InlineKeyboardButton(
#             "За неделю", callback_data="report:period:week")],
#         [InlineKeyboardButton(
#             "За месяц", callback_data="report:period:month")],
#         [InlineKeyboardButton(
#             "За семестр", callback_data="report:period:semester")],
#         cancel_btn()
#     ]
#     await q.edit_message_text(
#         "Выберите период:",
#         reply_markup=InlineKeyboardMarkup(kb)
#     )


# # =========================
# # ВЫБОР МЕСЯЦА
# # =========================

# async def show_months(q, context: ContextTypes.DEFAULT_TYPE):
#     today = date.today()
#     year = today.year

#     # месяцы текущего года до текущего
#     months = list(range(1, today.month + 1))

#     kb = [
#         [InlineKeyboardButton(
#             calendar.month_name[m],
#             callback_data=f"report:month:{m}"
#         )]
#         for m in months
#     ]
#     kb.append(cancel_btn())

#     await q.edit_message_text(
#         "Выберите месяц:",
#         reply_markup=InlineKeyboardMarkup(kb)
#     )


# # =========================
# # ОБРАБОТКА ПЕРИОДА
# # =========================

# async def report_period(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     q = update.callback_query
#     await q.answer()

#     period = q.data.split(":")[2]

#     # месяц → отдельный шаг
#     if period == "month":
#         await show_months(q, context)
#         return

#     await generate_and_send_report(q, context, period=period)


# async def report_month(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     q = update.callback_query
#     await q.answer()

#     month = int(q.data.split(":")[2])
#     await generate_and_send_report(q, context, period="month", month=month)


# # =========================
# # ГЕНЕРАЦИЯ
# # =========================

# async def generate_and_send_report(q, context: ContextTypes.DEFAULT_TYPE, period: str, month: int | None = None):
#     await q.message.delete()

#     status = await q.message.chat.send_message("Генерирую отчет...")
#     await q.message.chat.send_chat_action("upload_document")

#     report = build_report(
#         chat_id=q.from_user.id,
#         report_type=context.user_data["rtype"],
#         period=period,
#         student_uuid=context.user_data.get("student_uuid"),
#         month=month
#     )

#     path = generate_xlsx(report)

#     await q.message.chat.send_document(
#         document=open(path, "rb"),
#         filename="attendance_report.xlsx"
#     )

#     os.remove(path)
#     await status.delete()
#     await cleanup(q, context)


# # =========================
# # ОТМЕНА
# # =========================

# async def report_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     await update.callback_query.answer("Отменено")
#     await cleanup(update, context)


# # =========================
# # HANDLERS
# # =========================

# handler = CommandHandler("report", report_command)
# handler_type = CallbackQueryHandler(report_type, pattern="^report:type")
# handler_student = CallbackQueryHandler(
#     report_student, pattern="^report:student")
# handler_period = CallbackQueryHandler(report_period, pattern="^report:period")
# handler_month = CallbackQueryHandler(report_month, pattern="^report:month")
# handler_cancel = CallbackQueryHandler(report_cancel, pattern="^report:cancel")
