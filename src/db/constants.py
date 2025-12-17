from typing import Literal, List

DBName = Literal['users', 'groups',
                 'schedules_index', 'name_index', 'group_users', 'attendances', 'attendance_days']

DB_NAMES: List[DBName] = ['users', 'groups',
                          'schedules_index', 'name_index', 'group_users', 'attendances', 'attendance_days']
