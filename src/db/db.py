from src.db.models import Role
from src.config import ADMIN_CHATS
import json
import uuid
from pathlib import Path
from typing import Optional, TypeVar, List
from .constants import DB_NAMES, DBName
from .models import User, Schedule, Group, GroupUser, ScheduleIndex, UserAttendance, AttendanceDay

DB_PATH = Path("database")
SCHEDULES_PATH = DB_PATH / "schedules"
DB_PATH.mkdir(exist_ok=True)
SCHEDULES_PATH.mkdir(exist_ok=True)

T = TypeVar("T", User, Group, ScheduleIndex)

# ===== Инициализация базы данных =====


def init_database():
    """Инициализирует все файлы базы данных"""
    for db_name in DB_NAMES:
        path = DB_PATH / f"{db_name}.json"
        if not path.exists():
            with open(path, "w", encoding="utf-8") as f:
                json.dump([], f, indent='\t', ensure_ascii=False)

    print(
        f"[DB] Инициализировано {len(DB_NAMES)} таблиц: {', '.join(DB_NAMES)}")

# ===== Вспомогательные функции =====


def load_db(db_name: DBName) -> list[T]:
    path = DB_PATH / f"{db_name}.json"
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(db_name: DBName, data: list[T]):
    path = DB_PATH / f"{db_name}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

# ===== Функции для работы с расписаниями в отдельных файлах =====


def save_schedule_to_file(schedule: Schedule) -> str:
    """Сохраняет расписание в отдельный файл и возвращает путь"""
    file_path = SCHEDULES_PATH / f"{schedule['uuid']}.json"
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(schedule, f, indent=4, ensure_ascii=False)
    return str(file_path)


def load_schedule_from_file(schedule_uuid: str) -> Optional[Schedule]:
    """Загружает расписание из файла по UUID"""
    file_path = SCHEDULES_PATH / f"{schedule_uuid}.json"
    if not file_path.exists():
        return None
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def delete_schedule_file(schedule_uuid: str) -> bool:
    """Удаляет файл расписания"""
    file_path = SCHEDULES_PATH / f"{schedule_uuid}.json"
    if file_path.exists():
        file_path.unlink()
        return True
    return False

# ===== Индекс расписаний =====


def get_schedule_index() -> List[ScheduleIndex]:
    """Получает индекс всех расписаний"""
    return load_db("schedules_index")


def update_schedule_index(index: List[ScheduleIndex]):
    """Обновляет индекс расписаний"""
    save_db("schedules_index", index)


def add_to_schedule_index(schedule: Schedule, file_path: str):
    """Добавляет расписание в индекс"""
    index = get_schedule_index()

    # Удаляем старую запись с таким же full_name и group_uuid (если есть)
    index = [item for item in index
             if not (item['full_name'] == schedule['full_name'] and
                     item['group_uuid'] == schedule['group_uuid'])]

    index.append({
        'schedule_uuid': schedule['uuid'],
        'file_path': file_path,
        'group_uuid': schedule['group_uuid'],
        'group_name': schedule['group_name'],
        'group_name_add': schedule['group_name_add'],
        'full_name': schedule['full_name']
    })

    update_schedule_index(index)


def remove_from_schedule_index(schedule_uuid: str):
    """Удаляет расписание из индекса"""
    index = get_schedule_index()
    index = [item for item in index if item['schedule_uuid'] != schedule_uuid]
    update_schedule_index(index)

# ===== User CRUD =====


def get_user(chat_id: int) -> Optional[User]:
    users: list[User] = load_db("users")
    for user in users:
        if user["chat_id"] == chat_id:
            return user
    return None


def add_user(chat_id: int, username: Optional[str] = None, role: list[Role] = ["STUDENT"]) -> User:
    users: list[User] = load_db("users")

    # Проверяем, существует ли уже пользователь с таким chat_id
    existing_user = get_user(chat_id)
    if existing_user:
        # Проверяем и добавляем роль ADMIN если нужно
        if chat_id in ADMIN_CHATS and 'ADMIN' not in existing_user.get('roles', []):
            existing_user['roles'] = existing_user.get('roles', []) + ['ADMIN']
            save_db("users", users)

        # Обновляем username если он изменился
        if username and existing_user.get("username") != username:
            existing_user["username"] = username
            save_db("users", users)

        return existing_user

    # Определяем роли нового пользователя
    user_roles = role.copy()
    if chat_id in ADMIN_CHATS and 'ADMIN' not in user_roles:
        user_roles.append('ADMIN')

    # Создаем нового пользователя
    user: User = {
        "uuid": str(uuid.uuid4()),
        "chat_id": chat_id,
        "authorized": False,
        "name": None,
        "username": username,
        "email": None,
        "group_uuid": None,
        "roles": user_roles,
        "attendance_uuid": None  # Пока нет посещаемости
    }

    # Создаем запись посещаемости для пользователя
    from src.services.attendance import AttendanceService
    attendance_service = AttendanceService()
    attendance_service.create_attendance_for_user(user['uuid'])

    users.append(user)
    save_db("users", users)

    return user


def update_user(chat_id: int, **kwargs) -> User:
    users: list[User] = load_db("users")
    user_found = None

    for i, user in enumerate(users):
        if user["chat_id"] == chat_id:
            user_found = user
            break

    if user_found is None:
        return add_user(chat_id, kwargs.get("username"), kwargs.get("roles", ["STUDENT"]))

    if 'roles' in kwargs:
        new_roles = kwargs['roles']

        if chat_id in ADMIN_CHATS and 'ADMIN' not in new_roles:
            if 'ADMIN' not in new_roles:
                new_roles.append('ADMIN')
        elif chat_id not in ADMIN_CHATS and 'ADMIN' in new_roles:
            new_roles = [role for role in new_roles if role != 'ADMIN']

        user_found['roles'] = new_roles
    elif 'roles' not in kwargs and chat_id in ADMIN_CHATS:
        current_roles = user_found.get('roles', [])
        if 'ADMIN' not in current_roles:
            user_found['roles'] = current_roles + ['ADMIN']

    for key, value in kwargs.items():
        if key != 'roles':
            user_found[key] = value
    save_db("users", users)
    return user_found


def update_user_safe(chat_id: int, **kwargs) -> Optional[User]:
    try:
        return update_user(chat_id, **kwargs)
    except Exception as e:
        print(f"Ошибка при обновлении пользователя {chat_id}: {e}")
        return None


def update_user_roles(chat_id: int, roles_to_add: List[Role] = None,
                      roles_to_remove: List[Role] = None) -> Optional[User]:
    try:
        user = get_user(chat_id)
        if not user:
            return None

        current_roles = user.get('roles', []).copy()

        # Добавляем новые роли
        if roles_to_add:
            for role in roles_to_add:
                if role not in current_roles:
                    current_roles.append(role)

        # Удаляем указанные роли (с учетом проверки администратора)
        if roles_to_remove:
            for role in roles_to_remove:
                # Не позволяем удалить роль ADMIN если пользователь в списке админов
                if role == 'ADMIN' and chat_id in ADMIN_CHATS:
                    continue

                if role in current_roles:
                    current_roles.remove(role)

        # Обновляем пользователя
        return update_user(chat_id, roles=current_roles)

    except Exception as e:
        print(f"Ошибка при обновлении ролей пользователя {chat_id}: {e}")
        return None


def promote_to_admin(chat_id: int) -> Optional[User]:
    user = get_user(chat_id)
    if not user:
        return None

    current_roles = user.get('roles', [])
    if 'ADMIN' not in current_roles:
        return update_user(chat_id, roles=current_roles + ['ADMIN'])

    return user


def demote_from_admin(chat_id: int) -> Optional[User]:
    user = get_user(chat_id)
    if not user or 'ADMIN' not in user.get('roles', []):
        return user

    # Не позволяем удалить роль ADMIN если пользователь в списке админов
    if chat_id in ADMIN_CHATS:
        print(f"Предупреждение: Пользователь {chat_id} в списке ADMIN_CHATS, "
              f"роль ADMIN не удалена")
        return user

    new_roles = [role for role in user.get('roles', []) if role != 'ADMIN']
    return update_user(chat_id, roles=new_roles)


def sync_all_users_with_admin_list() -> dict:
    users = list_users()
    stats = {
        'admins_added': 0,
        'admins_removed': 0,
        'total_processed': len(users)
    }

    for user in users:
        chat_id = user.get('chat_id')
        if chat_id is None:
            continue

        current_roles = user.get('roles', [])
        is_in_admin_list = chat_id in ADMIN_CHATS
        has_admin_role = 'ADMIN' in current_roles

        if is_in_admin_list and not has_admin_role:
            # Добавляем роль ADMIN
            update_user(chat_id, roles=current_roles + ['ADMIN'])
            stats['admins_added'] += 1

        elif not is_in_admin_list and has_admin_role:
            # Удаляем роль ADMIN
            new_roles = [role for role in current_roles if role != 'ADMIN']
            update_user(chat_id, roles=new_roles)
            stats['admins_removed'] += 1

    return stats


def list_users() -> list[User]:
    return load_db("users")


def mark_all_users_unauthorized():
    users = list_users()
    for user in users:
        update_user(user['chat_id'], authorized=False)

# ===== GROUP CRUD =====


def list_groups() -> list[Group]:
    return load_db("groups")


def get_group(uuid: str) -> Optional[Group]:
    groups: list[Group] = load_db("groups")
    for group in groups:
        if group["uuid"] == uuid:
            return group
    return None


def add_group(uuid: str, name: str, user_uuids: list[str] = [], schedule_uuid: list[str] = []) -> Group:
    groups: list[Group] = load_db("groups")
    group: Group = {
        "uuid": uuid,
        "name": name,
        "users_uuids": user_uuids,
        "schedule_uuid": schedule_uuid
    }
    groups.append(group)
    save_db("groups", groups)
    return group


def update_group(uuid: str, **kwargs) -> Group:
    groups: list[Group] = load_db("groups")
    for group in groups:
        if group["uuid"] == uuid:
            group.update(kwargs)
            save_db("groups", groups)
            return group
    return add_group(uuid, kwargs.get("name", ""), kwargs.get("user_uuids", []), kwargs.get("schedule_uuid", []))


def get_groups_by_user_name(name: str) -> tuple[list[GroupUser], list[Group]]:
    groups: list[Group] = []
    group_users: list[GroupUser] = []
    name_index = load_db('name_index')
    if not name_index or not name_index.get(name.lower()):
        return [], []
    for uuid in name_index[name.lower()]:
        group_user = get_group_user(uuid)
        if group_user is None:
            continue
        group = get_group(group_user["group_uuid"])
        if group is None:
            continue
        group_users.append(group_user)
        groups.append(group)
    return group_users, groups


def get_group_by_chat_id(chat_id: int) -> Optional[Group]:
    user = get_user(chat_id)
    if user is None:
        return None
    return get_group(user['group_uuid'])

# ===== GROUP USERS CRUD =====


def list_group_users() -> list[GroupUser]:
    return load_db("group_users")


def get_group_user(uuid: str) -> Optional[GroupUser]:
    group_users = list_group_users()
    for group_user in group_users:
        if group_user["uuid"] == uuid:
            return group_user
    return None

# ===== SCHEDULE CRUD =====


def list_schedules() -> list[Schedule]:
    """Получает все расписания (загружает из файлов)"""
    index = get_schedule_index()
    schedules = []
    for item in index:
        schedule = load_schedule_from_file(item['schedule_uuid'])
        if schedule:
            schedules.append(schedule)
    return schedules


def get_schedule(schedule_uuid: str) -> Optional[Schedule]:
    """Получает расписание по UUID"""
    return load_schedule_from_file(schedule_uuid)


def get_schedules_by_group_uuid(group_uuid: str) -> list[Schedule]:
    """Получает все расписания группы"""
    index = get_schedule_index()
    schedules = []
    for item in index:
        if item['group_uuid'] == group_uuid:
            schedule = load_schedule_from_file(item['schedule_uuid'])
            if schedule:
                schedules.append(schedule)
    return schedules


def get_schedules_by_group_name(group_name: str) -> list[Schedule]:
    """Получает все расписания по названию группы"""
    index = get_schedule_index()
    schedules = []
    for item in index:
        if item['group_name'] == group_name:
            schedule = load_schedule_from_file(item['schedule_uuid'])
            if schedule:
                schedules.append(schedule)
    return schedules


def get_schedule_by_full_name(full_name: str) -> Optional[Schedule]:
    """Находит расписание по полному названию"""
    index = get_schedule_index()
    for item in index:
        if item['full_name'] == full_name:
            return load_schedule_from_file(item['schedule_uuid'])
    return None


def add_schedule(schedule: Schedule) -> Schedule:
    """Добавляет новое расписание"""
    file_path = save_schedule_to_file(schedule)

    add_to_schedule_index(schedule, file_path)

    groups: list[Group] = list_groups()
    for group in groups:
        if group["uuid"] == schedule["group_uuid"]:
            if schedule["uuid"] not in group.get("schedule_uuid", []):
                update_group(group["uuid"], schedule_uuid=[
                             *group.get('schedule_uuid', []), schedule["uuid"]])
            break

    return schedule


def update_schedule(schedule_uuid: str, **kwargs) -> Optional[Schedule]:
    """Обновляет расписание"""
    schedule = get_schedule(schedule_uuid)
    if schedule:
        schedule.update(kwargs)
        save_schedule_to_file(schedule)

        # Обновляем индекс
        index = get_schedule_index()
        for item in index:
            if item['schedule_uuid'] == schedule_uuid:
                if 'full_name' in kwargs:
                    item['full_name'] = kwargs['full_name']
                if 'group_name' in kwargs:
                    item['group_name'] = kwargs['group_name']
                if 'group_name_add' in kwargs:
                    item['group_name_add'] = kwargs['group_name_add']
                break
        update_schedule_index(index)

        return schedule
    return None


def delete_schedule(schedule_uuid: str) -> bool:
    """Удаляет расписание"""
    # Удаляем файл
    file_deleted = delete_schedule_file(schedule_uuid)

    # Удаляем из индекса
    remove_from_schedule_index(schedule_uuid)

    # Удаляем ссылку из группы
    schedule = get_schedule(schedule_uuid)
    if schedule:
        groups: list[Group] = load_db("groups")
        for group in groups:
            if group["uuid"] == schedule["group_uuid"]:
                if schedule_uuid in group["schedule_uuid"]:
                    group["schedule_uuid"].remove(schedule_uuid)
                    save_db("groups", groups)
                break

    return file_deleted

# ===== Вспомогательные функции =====


def cleanup_orphaned_schedule_files():
    """Очищает файлы расписаний, которых нет в индексе"""
    index = get_schedule_index()
    indexed_uuids = {item['schedule_uuid'] for item in index}

    deleted_count = 0
    for file_path in SCHEDULES_PATH.glob("*.json"):
        schedule_uuid = file_path.stem
        if schedule_uuid not in indexed_uuids:
            file_path.unlink()
            deleted_count += 1

    return deleted_count


# ===== ATTENDANCE CRUD =====
def get_user_attendance(user_uuid: str) -> Optional[UserAttendance]:
    """Получает посещаемость пользователя"""
    attendances: List[UserAttendance] = load_db("attendances")
    return next((a for a in attendances if a['uuid'] == user_uuid), None)


def get_attendance_day(attendance_day_uuid: str) -> Optional[AttendanceDay]:
    """Получает день посещаемости по UUID"""
    attendance_days: List[AttendanceDay] = load_db("attendance_days")
    return next((ad for ad in attendance_days if ad['uuid'] == attendance_day_uuid), None)


def update_attendance_day(attendance_day_uuid: str, **kwargs) -> Optional[AttendanceDay]:
    """Обновляет день посещаемости"""
    attendance_days: List[AttendanceDay] = load_db("attendance_days")

    for day in attendance_days:
        if day['uuid'] == attendance_day_uuid:
            day.update(kwargs)
            save_db("attendance_days", attendance_days)
            return day

    return None


def get_attendance_days_by_user(user_uuid: str) -> List[AttendanceDay]:
    """Получает все дни посещаемости пользователя"""
    attendance_days: List[AttendanceDay] = load_db("attendance_days")
    return [ad for ad in attendance_days if ad['user_uuid'] == user_uuid]
