import uuid
from datetime import datetime
from typing import List, Dict, Optional
from src.db import (
    get_user, get_schedule, get_schedules_by_group_uuid,
    list_users, save_db, load_db
)
from src.db.models import AttendanceDay, UserAttendance


class AttendanceService:
    """Сервис для работы с посещаемостью"""

    def __init__(self):
        pass

    def create_attendance_for_user(self, user_uuid: str) -> str:
        """Создает запись посещаемости для пользователя"""
        attendances: List[UserAttendance] = load_db("attendances")

        # Проверяем, есть ли уже посещаемость у пользователя
        existing = next(
            (a for a in attendances if a['uuid'] == user_uuid), None)
        if existing:
            return user_uuid  # Уже существует

        # Создаем новую запись
        attendance: UserAttendance = {
            'uuid': user_uuid,
            'attendance_days': []
        }

        attendances.append(attendance)
        save_db("attendances", attendances)

        return user_uuid

    def create_attendance_days_for_user(self, user_uuid: str, group_uuid: str) -> List[str]:
        """
        Создает дни посещаемости для пользователя на основе расписания группы
        Возвращает список UUID созданных дней
        """
        # Получаем расписания группы
        schedules = get_schedules_by_group_uuid(group_uuid)
        if not schedules:
            return []

        # Получаем все дни посещаемости
        attendance_days: List[AttendanceDay] = load_db("attendance_days")

        # Получаем посещаемость пользователя
        attendances: List[UserAttendance] = load_db("attendances")
        user_attendance = next(
            (a for a in attendances if a['uuid'] == user_uuid), None)

        if not user_attendance:
            # Создаем посещаемость если ее нет
            user_attendance_uuid = self.create_attendance_for_user(user_uuid)
            attendances = load_db("attendances")  # Перезагружаем
            user_attendance = next(
                (a for a in attendances if a['uuid'] == user_uuid), None)

        if not user_attendance:
            return []

        created_days = []

        # Для каждого расписания группы
        for schedule in schedules:
            for schedule_day in schedule['days']:
                # Проверяем, существует ли уже такой день посещаемости
                existing_day = next(
                    (ad for ad in attendance_days
                     if ad['schedule_day_uuid'] == schedule_day['uuid'] and
                        ad['user_uuid'] == user_uuid),
                    None
                )

                if existing_day:
                    continue  # Уже существует

                # Создаем новый день посещаемости
                attendance_day: AttendanceDay = {
                    'uuid': str(uuid.uuid4()),
                    'schedule_day_uuid': schedule_day['uuid'],
                    'user_uuid': user_uuid,
                    'pair_number': schedule_day['pair_number'],
                    'week_number': schedule_day['week_number'],
                    'weekday': schedule_day['weekday'],
                    'lesson_type': 'ONLINE' if schedule_day['building'] == 'ONLINE' else 'IN_PERSON',
                    'attended': False,
                    'attended_at': None,
                    'created_at': datetime.now().isoformat()
                }

                attendance_days.append(attendance_day)

                # Добавляем в список пользователя
                if attendance_day['uuid'] not in user_attendance['attendance_days']:
                    user_attendance['attendance_days'].append(
                        attendance_day['uuid'])

                created_days.append(attendance_day['uuid'])

        # Сохраняем изменения
        save_db("attendance_days", attendance_days)
        save_db("attendances", attendances)

        return created_days

    def mark_attendance(self, user_uuid: str, schedule_day_uuid: str, attended: bool = True) -> bool:
        """Отмечает посещаемость пользователя на конкретной паре"""
        attendance_days: List[AttendanceDay] = load_db("attendance_days")

        # Ищем день посещаемости
        attendance_day = next(
            (ad for ad in attendance_days
             if ad['schedule_day_uuid'] == schedule_day_uuid and
                ad['user_uuid'] == user_uuid),
            None
        )

        if not attendance_day:
            return False

        # Обновляем статус
        attendance_day['attended'] = attended
        attendance_day['attended_at'] = datetime.now(
        ).isoformat() if attended else None

        # Сохраняем изменения
        save_db("attendance_days", attendance_days)

        return True

    def get_user_attendance_stats(self, user_uuid: str) -> Dict:
        """Получает статистику посещаемости пользователя"""
        attendance_days: List[AttendanceDay] = load_db("attendance_days")

        # Фильтруем дни пользователя
        user_days = [
            ad for ad in attendance_days if ad['user_uuid'] == user_uuid]

        if not user_days:
            return {
                'total': 0,
                'attended': 0,
                'percentage': 0,
                'by_type': {'IN_PERSON': 0, 'ONLINE': 0},
                'by_weekday': {i: 0 for i in range(1, 8)}
            }

        # Считаем статистику
        total = len(user_days)
        attended = len([d for d in user_days if d['attended']])
        percentage = (attended / total * 100) if total > 0 else 0

        # По типам занятий
        by_type = {
            'IN_PERSON': len([d for d in user_days if d['lesson_type'] == 'IN_PERSON' and d['attended']]),
            'ONLINE': len([d for d in user_days if d['lesson_type'] == 'ONLINE' and d['attended']])
        }

        # По дням недели
        by_weekday = {i: 0 for i in range(1, 8)}
        for day in user_days:
            if day['attended']:
                by_weekday[day['weekday']] += 1

        return {
            'total': total,
            'attended': attended,
            'percentage': round(percentage, 1),
            'by_type': by_type,
            'by_weekday': by_weekday
        }

    def get_group_attendance_stats(self, group_uuid: str) -> Dict:
        """Получает статистику посещаемости по группе"""
        # Получаем всех пользователей группы
        users = list_users()
        group_users = [u for u in users if u.get('group_uuid') == group_uuid]

        group_stats = {
            'total_students': len(group_users),
            'students_with_attendance': 0,
            'average_percentage': 0,
            'student_stats': []
        }

        if not group_users:
            return group_stats

        # Собираем статистику по каждому студенту
        total_percentage = 0
        students_with_stats = 0

        for user in group_users:
            stats = self.get_user_attendance_stats(user['uuid'])

            if stats['total'] > 0:  # Есть данные о посещаемости
                students_with_stats += 1
                total_percentage += stats['percentage']

                group_stats['student_stats'].append({
                    'user_uuid': user['uuid'],
                    'name': user.get('name', 'Неизвестно'),
                    'total': stats['total'],
                    'attended': stats['attended'],
                    'percentage': stats['percentage']
                })

        group_stats['students_with_attendance'] = students_with_stats
        group_stats['average_percentage'] = round(
            total_percentage / students_with_stats, 1) if students_with_stats > 0 else 0

        # Сортируем по проценту посещаемости
        group_stats['student_stats'].sort(
            key=lambda x: x['percentage'], reverse=True)

        return group_stats

    def update_attendance_on_schedule_change(self, group_uuid: str) -> int:
        """
        Обновляет дни посещаемости при изменении расписания
        Возвращает количество добавленных дней
        """
        # Получаем всех пользователей группы
        users = list_users()
        group_users = [u for u in users if u.get('group_uuid') == group_uuid]

        if not group_users:
            return 0

        total_added = 0

        # Для каждого пользователя создаем недостающие дни
        for user in group_users:
            added = self.create_attendance_days_for_user(
                user['uuid'], group_uuid)
            total_added += len(added)

        return total_added

    def get_today_attendance_for_user(self, user_uuid: str) -> List[AttendanceDay]:
        """Получает сегодняшние пары пользователя"""
        from datetime import datetime

        today = datetime.now()
        year, week_num, weekday = today.isocalendar()

        attendance_days: List[AttendanceDay] = load_db("attendance_days")

        # Фильтруем по пользователю, неделе и дню недели
        today_days = [
            ad for ad in attendance_days
            if ad['user_uuid'] == user_uuid and
            ad['week_number'] == week_num and
            ad['weekday'] == weekday
        ]

        # Сортируем по номеру пары
        today_days.sort(key=lambda x: x['pair_number'])

        return today_days

    def get_attendance_by_schedule_day(self, schedule_day_uuid: str) -> List[Dict]:
        """Получает список кто посетил/не посетил конкретную пару"""
        attendance_days: List[AttendanceDay] = load_db("attendance_days")

        # Находим все записи для этой пары
        day_attendances = [
            ad for ad in attendance_days if ad['schedule_day_uuid'] == schedule_day_uuid]

        result = []
        for ad in day_attendances:
            user = get_user(ad['user_uuid'])
            result.append({
                'user_uuid': ad['user_uuid'],
                'name': user.get('name', 'Неизвестно') if user else 'Неизвестно',
                'attended': ad['attended'],
                'attended_at': ad['attended_at'],
                'lesson_type': ad['lesson_type']
            })

        return result

    def get_schedule_day_uuid_by_pair(self, schedule_uuid: str, week_number: int, weekday: int, pair_number: int) -> Optional[str]:
        """Получает UUID дня расписания по параметрам"""
        schedule = get_schedule(schedule_uuid)
        if not schedule:
            return None

        for day in schedule['days']:
            if (day['week_number'] == week_number and
                day['weekday'] == weekday and
                    day['pair_number'] == pair_number):
                return day['uuid']
        return None

    def get_attendance_day_by_schedule(self, user_uuid: str, schedule_day_uuid: str) -> Optional[AttendanceDay]:
        """Получает день посещаемости пользователя по дню расписания"""
        attendance_days: List[AttendanceDay] = load_db("attendance_days")
        return next(
            (ad for ad in attendance_days
             if ad['user_uuid'] == user_uuid and ad['schedule_day_uuid'] == schedule_day_uuid),
            None
        )

    def mark_attendance_for_pair(self, user_uuid: str, schedule_uuid: str, week_number: int,
                                 weekday: int, pair_number: int, attended: bool = True) -> bool:
        """Отмечает посещаемость пользователя на конкретной паре"""
        # Получаем UUID дня расписания
        schedule_day_uuid = self.get_schedule_day_uuid_by_pair(
            schedule_uuid, week_number, weekday, pair_number)
        if not schedule_day_uuid:
            return False

        attendance_days: List[AttendanceDay] = load_db("attendance_days")

        # Ищем существующий день посещаемости в списке
        existing_index = -1
        for i, day in enumerate(attendance_days):
            if (day['user_uuid'] == user_uuid and
                    day['schedule_day_uuid'] == schedule_day_uuid):
                existing_index = i
                break

        if existing_index >= 0:
            # Обновляем существующую запись в списке
            attendance_days[existing_index]['attended'] = attended
            attendance_days[existing_index]['attended_at'] = datetime.now(
            ).isoformat() if attended else None
        else:
            # Создаем новую запись
            schedule = get_schedule(schedule_uuid)
            if not schedule:
                return False

            # Ищем день в расписании
            schedule_day = None
            for day in schedule['days']:
                if (day['week_number'] == week_number and
                    day['weekday'] == weekday and
                        day['pair_number'] == pair_number):
                    schedule_day = day
                    break

            if not schedule_day:
                return False

            new_attendance_day: AttendanceDay = {
                'uuid': str(uuid.uuid4()),
                'schedule_day_uuid': schedule_day_uuid,
                'user_uuid': user_uuid,
                'pair_number': pair_number,
                'week_number': week_number,
                'weekday': weekday,
                'lesson_type': 'ONLINE' if schedule_day['building'] == 'ONLINE' else 'IN_PERSON',
                'attended': attended,
                'attended_at': datetime.now().isoformat() if attended else None,
                'created_at': datetime.now().isoformat()
            }
            attendance_days.append(new_attendance_day)

        save_db("attendance_days", attendance_days)
        return True

    def mark_group_attendance(self, group_uuid: str, schedule_uuid: str, week_number: int,
                              weekday: int, pair_number: int, user_attendance: Dict[str, bool]) -> Dict:
        """Отмечает посещаемость для всей группы"""
        results = {'success': 0, 'failed': 0, 'total': len(user_attendance)}

        for user_uuid, attended in user_attendance.items():
            success = self.mark_attendance_for_pair(
                user_uuid, schedule_uuid, week_number, weekday, pair_number, attended
            )
            if success:
                results['success'] += 1
            else:
                results['failed'] += 1

        return results
