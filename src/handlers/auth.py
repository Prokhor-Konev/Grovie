from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    CommandHandler, MessageHandler, ConversationHandler,
    filters, ContextTypes,
    CallbackQueryHandler,
)
from src.db import get_user, get_groups_by_user_name, get_group, update_group, update_user, get_group_user

from src.services import AuthService
from src.utils.utilites import get_role_name

ASK_LOGIN, ASK_PASSWORD, ASK_GROUP = range(3)

# ===== Команда /auth =====


async def auth_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = get_user(chat_id)

    if user and user["authorized"]:
        await update.message.reply_text("Вы уже авторизованы.")
        return ConversationHandler.END
    else:
        return await start_auth(update, context)

# ===== Delete Messages =====


async def delete_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ids = context.user_data.get('to_delete', [])
    await update.effective_chat.delete_messages(ids)

# ===== ConversationHandler: логин/пароль =====


async def start_auth(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = await update.message.reply_text("Введите логин:")
    context.user_data['to_delete'] = []
    context.user_data['to_delete'].append(message.id)
    return ASK_LOGIN


async def get_login(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["login"] = update.message.text
    message = await update.message.reply_text("Введите пароль:")
    context.user_data['to_delete'].append(message.id)
    context.user_data['to_delete'].append(update.message.id)
    return ASK_PASSWORD


async def get_password(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text
    login = context.user_data["login"]

    loading_message = await update.message.reply_text('Загрузка данных... Пожалуйста, подождите')
    login_data = await AuthService().login(login, password)
    name, email = login_data.get('name', None), login_data.get('email', None)
    context.user_data['to_delete'].append(update.message.id)

    keyboard = []
    if name is None or login_data.get('error', False):
        await update.message.reply_text(f"❌ Ошибка авторизации. Причина: {login_data.get('reason', '')}")
        context.user_data['to_delete'].append(loading_message.id)
        await delete_messages(update, context)
        return ConversationHandler.END
    else:
        group_users, groups = get_groups_by_user_name(name)

        # build keyboard: each group on its own row
        keyboard = []
        for idx, group in enumerate(groups):
            # используем uuid из group_users[idx] or group (в зависимости где uuid хранится)
            gu = group_users[idx]
            uuid = gu.get("uuid")  # убедись, что uuid хранится именно так
            button = InlineKeyboardButton(
                text=group["name"],
                callback_data=f"select_group_{uuid}"
            )
            keyboard.append([button])

        await update.effective_chat.delete_message(loading_message.id)
        await update.message.reply_text(
            f"🔍 Найдено {len(groups)} групп(-а) для Вас.\nВыберите подходящий вариант:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    context.user_data['name'] = name
    context.user_data['email'] = email
    return ASK_GROUP


async def select_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    callback_data = query.data or ""
    if not callback_data:
        await query.edit_message_text("❌ Неизвестный выбор")
        await delete_messages(update, context)
        return ConversationHandler.END

    if callback_data.startswith('select_group_'):
        uuid = callback_data.replace('select_group_', '')
        group_user = get_group_user(uuid)
        if not group_user:
            await query.edit_message_text("❌ Группа не найдена (временная ошибка).")
            await delete_messages(update, context)
            return ConversationHandler.END
        group = get_group(group_user['group_uuid'])
        name = context.user_data.get('name', '')
        email = context.user_data.get('email', '')
        user = update_user(
            update.effective_chat.id,
            authorized=True,
            name=name,
            email=email,
            group_uuid=group['uuid'],
            roles=group_user['roles']
        )
        update_group(
            group['uuid'],
            users_uuids=list(set([*group['users_uuids'], user['uuid']]))
        )

        from src.services.attendance import AttendanceService
        attendance_service = AttendanceService()

        attendance_uuid = attendance_service.create_attendance_for_user(
            user['uuid'])

        update_user(
            user['chat_id'],
            attendance_uuid=attendance_uuid
        )

        attendance_service.create_attendance_days_for_user(
            user['uuid'], group['uuid'])

        role_names = [get_role_name(role) for role in user['roles']]

        await query.edit_message_text(
            f"✅ Авторизация завершена!\n\n"
            f"👤 {name}\n"
            f"✉️ Email: {email}\n"
            f"🏫 Группа: {group['name']}\n"
            f"Должности: {', '.join(role_names)}\n\n"
            f"Теперь вам доступен полный функционал бота!\n"
            f"Для начала работы отправьте команду /start"
        )

    else:
        await query.edit_message_text("❌ Неизвестный выбор")

    await delete_messages(update, context)
    return ConversationHandler.END


auth_conversation_handler = ConversationHandler(
    entry_points=[CommandHandler("auth", auth_command)],
    states={
        ASK_LOGIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_login)],
        ASK_PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_password)],
        ASK_GROUP: [CallbackQueryHandler(
            select_group, pattern=r'^select_group_')]
    },
    fallbacks=[]
)
