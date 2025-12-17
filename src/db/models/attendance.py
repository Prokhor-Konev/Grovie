from typing import TypedDict, Literal, Optional, List


class AttendanceDay(TypedDict):
    uuid: str
    schedule_day_uuid: str  # Ссылка на день в расписании
    user_uuid: str          # Ссылка на пользователя
    pair_number: int        # Номер пары
    week_number: int        # Номер недели
    weekday: int           # День недели (1-7)
    lesson_type: Literal['IN_PERSON', 'ONLINE']  # Тип занятия
    attended: bool         # Посетил ли пару
    attended_at: Optional[str]  # Когда отметился (ISO format)
    created_at: str        # Дата создания (ISO format)


class UserAttendance(TypedDict):
    uuid: str              # UUID пользователя
    attendance_days: List[str]  # Список UUID дней посещаемости
