from src.config import ADMIN_CHATS
from src.db import list_users, update_user
from typing import List
from src.db.models import Role
import math


def get_role_name(role: Role) -> str:
    """Получает русскоязычное название роли"""
    match role:
        case 'MANAGER':
            return 'Староста'
        case 'ADMIN':
            return 'Администратор'
        case 'PROFESSOR':
            return 'Преподаватель'
        case 'STUDENT':
            return 'Студент'
        case _:
            return 'Неизвестная роль'


def format_roles(roles: List[Role]) -> str:
    """Форматирует список ролей для отображения"""
    role_names = [get_role_name(role) for role in roles]
    return ', '.join(role_names)


def has_required_roles(user_roles: List[Role], required_roles: List[Role]) -> bool:
    if not required_roles:  # Если роли не указаны - доступ для всех
        return True

    return any(role in user_roles for role in required_roles)


def sync_admin_roles() -> dict:
    users = list_users()
    stats = {'added': 0, 'removed': 0, 'total': len(users)}

    for user in users:
        chat_id = user.get('chat_id')
        current_roles = user.get('roles', [])

        if chat_id is None:
            continue

        # Проверяем, должен ли пользователь быть администратором
        should_be_admin = chat_id in ADMIN_CHATS
        is_admin = 'ADMIN' in current_roles

        if should_be_admin and not is_admin:
            # Добавляем роль ADMIN
            new_roles = current_roles + ['ADMIN']
            update_user(chat_id, roles=new_roles)
            stats['added'] += 1

        elif not should_be_admin and is_admin:
            # Удаляем роль ADMIN (но оставляем другие роли)
            new_roles = [role for role in current_roles if role != 'ADMIN']
            update_user(chat_id, roles=new_roles)
            stats['removed'] += 1

    return stats


def get_admin_users() -> List[dict]:
    """Получает список всех администраторов"""
    users = list_users()
    admins = []

    for user in users:
        if 'ADMIN' in user.get('roles', []):
            admins.append({
                'chat_id': user.get('chat_id'),
                'name': user.get('name', 'Неизвестно'),
                'username': user.get('username', 'Нет'),
                'authorized': user.get('authorized', False)
            })

    return admins


def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Рассчитывает расстояние между двумя точками в метрах"""
    R = 6371000  # Радиус Земли в метрах

    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)

    a = (math.sin(delta_lat / 2) * math.sin(delta_lat / 2) +
         math.cos(lat1_rad) * math.cos(lat2_rad) *
         math.sin(delta_lon / 2) * math.sin(delta_lon / 2))

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    distance = R * c

    return distance


def is_within_radius(lat1: float, lon1: float, lat2: float, lon2: float, radius_meters: float = 500) -> bool:
    """Проверяет, находится ли точка в пределах радиуса"""
    distance = calculate_distance(lat1, lon1, lat2, lon2)
    return distance <= radius_meters


def validate_geolocation(latitude: float, longitude: float) -> bool:
    """Проверяет валидность координат"""
    return -90 <= latitude <= 90 and -180 <= longitude <= 180
