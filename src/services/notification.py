from typing import List, Optional, Union
from pathlib import Path
from telegram import Bot, InputFile
from telegram.error import TelegramError
from src.db import list_users, get_group
from src.db.models import User
import logging

logger = logging.getLogger(__name__)


class NotificationService:
    """Сервис для отправки уведомлений пользователям"""

    def __init__(self, bot: Bot):
        self.bot = bot

    async def send_to_user(self,
                           chat_id: int,
                           message: str,
                           parse_mode: Optional[str] = None,
                           file_path: Optional[str] = None,
                           file_type: str = 'document') -> bool:
        try:
            if file_path and Path(file_path).exists():
                with open(file_path, 'rb') as file:
                    if file_type == 'photo':
                        await self.bot.send_photo(
                            chat_id=chat_id,
                            photo=InputFile(file),
                            caption=message,
                            parse_mode=parse_mode
                        )
                    elif file_type == 'video':
                        await self.bot.send_video(
                            chat_id=chat_id,
                            video=InputFile(file),
                            caption=message,
                            parse_mode=parse_mode
                        )
                    else:  # document
                        await self.bot.send_document(
                            chat_id=chat_id,
                            document=InputFile(file),
                            caption=message,
                            parse_mode=parse_mode
                        )
            else:
                await self.bot.send_message(
                    chat_id=chat_id,
                    text=message,
                    parse_mode=parse_mode
                )
            logger.info(f"Уведомление отправлено пользователю {chat_id}")
            return True
        except TelegramError as e:
            logger.error(
                f"Ошибка отправки уведомления пользователю {chat_id}: {e}")
            return False
        except Exception as e:
            logger.error(
                f"Непредвиденная ошибка при отправке пользователю {chat_id}: {e}")
            return False

    async def send_to_group_users(self,
                                  group_uuid: str,
                                  message: str,
                                  exclude_chat_ids: Optional[List[int]] = None,
                                  parse_mode: Optional[str] = None,
                                  file_path: Optional[str] = None,
                                  file_type: str = 'document') -> dict:
        group = get_group(group_uuid)
        if not group:
            return {'success': 0, 'failed': 0, 'total': 0, 'error': 'Группа не найдена'}

        users = list_users()
        group_users = [user for user in users if user.get(
            'group_uuid') == group_uuid and user.get('authorized')]

        if exclude_chat_ids is None:
            exclude_chat_ids = []

        results = {'success': 0, 'failed': 0, 'total': len(group_users)}

        for user in group_users:
            chat_id = user.get('chat_id')
            if not chat_id or chat_id in exclude_chat_ids:
                continue

            success = await self.send_to_user(
                chat_id=chat_id,
                message=message,
                parse_mode=parse_mode,
                file_path=file_path,
                file_type=file_type
            )

            if success:
                results['success'] += 1
            else:
                results['failed'] += 1

        return results

    async def send_to_all_users(self,
                                message: str,
                                exclude_chat_ids: Optional[List[int]] = None,
                                parse_mode: Optional[str] = None,
                                file_path: Optional[str] = None,
                                file_type: str = 'document',
                                only_authorized: bool = True) -> dict:
        users = list_users()
        if only_authorized:
            users = [user for user in users if user.get('authorized')]

        if exclude_chat_ids is None:
            exclude_chat_ids = []

        results = {'success': 0, 'failed': 0, 'total': len(users)}

        for user in users:
            chat_id = user.get('chat_id')
            if not chat_id or chat_id in exclude_chat_ids:
                continue

            success = await self.send_to_user(
                chat_id=chat_id,
                message=message,
                parse_mode=parse_mode,
                file_path=file_path,
                file_type=file_type
            )

            if success:
                results['success'] += 1
            else:
                results['failed'] += 1

        return results

    async def send_to_role_users(self,
                                 role: str,
                                 message: str,
                                 exclude_chat_ids: Optional[List[int]] = None,
                                 parse_mode: Optional[str] = None,
                                 file_path: Optional[str] = None,
                                 file_type: str = 'document',
                                 only_authorized: bool = True) -> dict:
        users = list_users()

        if only_authorized:
            users = [user for user in users if user.get('authorized')]

        role_users = []
        for user in users:
            user_roles = user.get('roles', [])

            # Проверяем наличие роли разными способами
            found = False

            # Способ 1: Если roles - список
            if isinstance(user_roles, list):
                for r in user_roles:
                    if isinstance(r, str) and r.upper() == role.upper():
                        found = True
                        break

            # Способ 2: Если roles - строка (на всякий случай)
            elif isinstance(user_roles, str):
                if role.upper() in user_roles.upper():
                    found = True

            if found:
                role_users.append(user)

        if exclude_chat_ids is None:
            exclude_chat_ids = []

        results = {'success': 0, 'failed': 0, 'total': len(role_users)}

        for user in role_users:
            chat_id = user.get('chat_id')
            if not chat_id or chat_id in exclude_chat_ids:
                continue

            success = await self.send_to_user(
                chat_id=chat_id,
                message=message,
                parse_mode=parse_mode,
                file_path=file_path,
                file_type=file_type
            )

            if success:
                results['success'] += 1
            else:
                results['failed'] += 1

        return results
