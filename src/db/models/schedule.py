from typing import TypedDict, List, Literal, Optional


class ScheduleDay(TypedDict):
    uuid: str
    pair_number: int
    week_number: int
    weekday: int  # 1-Понедельник, 7-Воскресенье
    timeFrom: str  # ISO format
    timeTo: str    # ISO format
    name: str
    type: Literal['SEMINAR', 'LECTURE', 'LAB', 'OTHER']
    building: Literal['MAIN', 'FREZER', 'ONLINE', 'OTHER']
    classroom: str
    professor: str
    subgroup: Literal['ALL', 'A', 'B']


class Schedule(TypedDict):
    uuid: str
    group_uuid: str
    group_name: str  # Без скобок (основное название)
    group_name_add: str  # Данные из скобок (если есть)
    # Полное название (group_name + приставка в скобках если есть)
    full_name: str
    days: List[ScheduleDay]

# Индекс для быстрого поиска расписаний


class ScheduleIndex(TypedDict):
    schedule_uuid: str
    file_path: str  # Путь к файлу с расписанием
    group_uuid: str
    group_name: str
    group_name_add: str
    full_name: str

# Новые типы для сервиса


class WeekInfo(TypedDict):
    year: int
    week_number: int
    start_date: str  # ISO format
    end_date: str    # ISO format
    can_go_forward: bool
    can_go_backward: bool


class DaySchedule(TypedDict):
    date: str  # ISO format
    weekday: int
    pairs: List[ScheduleDay]


class WeekSchedule(TypedDict):
    week_info: WeekInfo
    days: List[DaySchedule]
