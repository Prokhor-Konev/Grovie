# schedule_service.py
import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from src.db import db
from src.db.models import Schedule, ScheduleDay, WeekInfo, DaySchedule, WeekSchedule
from src.parsers import EduParser
from src.parsers.pdf_parser import PDFParser


class ScheduleService:
    def __init__(self):
        self.parser = EduParser()
        self.pdf_parser = PDFParser()

    # ==================== Методы загрузки и парсинга ====================

    def download(self) -> Dict:
        """Скачивает все расписания с сайта"""
        result = self.parser.run(
            page_url='https://edu.stankin.ru/course/view.php?id=11557',
            keyword="Расписание",
            file_extensions=['.pdf'],
            download_dir="data/schedules",
            exclude_keywords=['экзамен']
        )
        return result

    def parse_all_schedules(self) -> List[Schedule]:
        """Парсит все скачанные PDF файлы и сохраняет в БД"""
        return self.pdf_parser.parse_all()

    def update_schedules(self) -> List[Schedule]:
        """Обновляет расписания (скачивает + парсит)"""
        self.download()
        self.parse_all_schedules()

    # ==================== Методы для работы с расписаниями ====================

    def get_group_schedules(self, group_uuid: str) -> List[Schedule]:
        """Получает все расписания группы"""
        return db.get_schedules_by_group_uuid(group_uuid)

    def get_group_schedules_by_name(self, group_name: str) -> List[Schedule]:
        """Получает все расписания по названию группы"""
        return db.get_schedules_by_group_name(group_name)

    def get_available_schedule_uuids(self, group_uuid: str) -> List[str]:
        """Получает список UUID расписаний группы"""
        group = db.get_group(group_uuid)
        if group:
            return group.get('shedule_uuid', [])
        return []

    def get_schedule_with_add(self, group_uuid: str, group_add: str = "") -> Optional[Schedule]:
        """
        Получает конкретное расписание группы

        Args:
            group_uuid: UUID группы
            group_add: приставка расписания (01, 04, ГМУ и т.д.)
        """
        schedules = self.get_group_schedules(group_uuid)

        if not group_add:
            # Если приставка не указана, берем первое расписание без приставки
            for schedule in schedules:
                if not schedule['group_name_add']:
                    return schedule
            # Или первое попавшееся
            return schedules[0] if schedules else None

        # Ищем расписание с указанной приставкой
        for schedule in schedules:
            if schedule['group_name_add'] == group_add:
                return schedule

        return None

    def get_all_schedules_info(self) -> List[Dict]:
        """Получает информацию обо всех расписаниях"""
        schedules = db.list_schedules()
        result = []

        for schedule in schedules:
            group = db.get_group(schedule['group_uuid'])
            group_name = group['name'] if group else "Неизвестно"
            group_name_add = f" ({schedule['group_name_add']})" if schedule['group_name_add'] else ''
            result.append({
                'schedule_uuid': schedule['uuid'],
                'group_uuid': schedule['group_uuid'],
                'group_name': schedule['group_name'],
                'group_name_add': schedule['group_name_add'],
                'full_group_name': schedule['full_name'],
                'actual_group_name': group_name,
                'pairs_count': len(schedule['days']),
                'has_main_group': group is not None
            })

        return result

    # ==================== Методы для работы с конкретным расписанием ====================

    def get_schedule_service(self, schedule_uuid: str) -> Optional['GroupScheduleService']:
        """Возвращает сервис для работы с конкретным расписанием"""
        schedule = db.get_schedule(schedule_uuid)
        if schedule:
            return GroupScheduleService(schedule)
        return None

    def get_group_schedule_service(self, group_uuid: str, group_add: str = "") -> Optional['GroupScheduleService']:
        """Возвращает сервис для работы с расписанием группы"""
        schedule = self.get_schedule_with_add(group_uuid, group_add)
        if schedule:
            return GroupScheduleService(schedule)
        return None

    # ==================== Утилиты ====================

    def find_schedule_by_full_name(self, full_name: str) -> Optional[Schedule]:
        """Находит расписание по полному названию (с приставкой)"""
        return db.get_schedule_by_full_name(full_name)

    def cleanup_old_schedules(self) -> int:
        """Удаляет старые расписания и возвращает количество удаленных"""
        schedules = db.list_schedules()
        groups = db.list_groups()

        deleted_count = 0

        # Находим расписания без группы
        for schedule in schedules:
            group_exists = any(g['uuid'] == schedule['group_uuid']
                               for g in groups)
            if not group_exists:
                db.delete_schedule(schedule['uuid'])
                deleted_count += 1

        # Очищаем ссылки в группах
        for group in groups:
            valid_schedule_uuids = []
            for schedule_uuid in group.get('schedule_uuid', []):
                schedule = db.get_schedule(schedule_uuid)
                if schedule:
                    valid_schedule_uuids.append(schedule_uuid)

            if len(valid_schedule_uuids) != len(group.get('schedule_uuid', [])):
                group['schedule_uuid'] = valid_schedule_uuids
                db.save_db('groups', groups)

        # Очищаем orphaned файлы
        orphaned_deleted = db.cleanup_orphaned_schedule_files()
        deleted_count += orphaned_deleted

        return deleted_count


class GroupScheduleService:
    """Сервис для работы с конкретным расписанием"""

    def __init__(self, schedule: Schedule):
        self.schedule = schedule
        self.schedule_uuid = schedule['uuid']
        self.group_uuid = schedule['group_uuid']
        self.group_name = schedule['group_name']
        self.group_name_add = schedule['group_name_add']

        # Сортируем и группируем дни
        self.sorted_days = sorted(
            schedule['days'],
            key=lambda x: (x['week_number'], x['weekday'], x['timeFrom'])
        )

        # Группируем дни по неделям
        self.days_by_week: Dict[int, List[ScheduleDay]] = {}
        for day in self.sorted_days:
            week_num = day['week_number']
            if week_num not in self.days_by_week:
                self.days_by_week[week_num] = []
            self.days_by_week[week_num].append(day)

    def _get_week_info(self, week_offset: int = 0) -> WeekInfo:
        """Получает информацию о неделе с учетом смещения"""
        today = datetime.now()
        year, week_num, weekday = today.isocalendar()

        # Применяем смещение
        target_week_num = week_num + week_offset

        # Корректировка для перехода через границу года
        if target_week_num < 1:
            # Переход на предыдущий год
            last_day_of_prev_year = datetime(year - 1, 12, 31)
            _, prev_year_last_week, _ = last_day_of_prev_year.isocalendar()
            actual_week_num = prev_year_last_week + target_week_num
            actual_year = year - 1
        elif target_week_num > 52:
            # Проверяем недели в следующем году
            next_year = year + 1
            dec_31 = datetime(next_year, 12, 31)
            _, weeks_in_next_year, _ = dec_31.isocalendar()

            if target_week_num > 52 + weeks_in_next_year:
                actual_week_num = weeks_in_next_year
                actual_year = next_year
            else:
                actual_week_num = target_week_num - 52
                actual_year = next_year
        else:
            actual_week_num = target_week_num
            actual_year = year

        # Дата начала недели (понедельник)
        start_of_current_week = today - timedelta(days=weekday - 1)
        start_of_target_week = start_of_current_week + \
            timedelta(weeks=week_offset)
        end_of_target_week = start_of_target_week + timedelta(days=6)

        # Проверяем возможность смещения
        all_weeks = list(self.days_by_week.keys())
        min_week = min(all_weeks) if all_weeks else 1
        max_week = max(all_weeks) if all_weeks else 52

        return WeekInfo(
            year=actual_year,
            week_number=actual_week_num,
            start_date=start_of_target_week.isoformat(),
            end_date=end_of_target_week.isoformat(),
            can_go_forward=(actual_week_num + 1) <= max_week,
            can_go_backward=(actual_week_num - 1) >= min_week
        )

    def get_week_schedule(self, week_offset: int = 0) -> WeekSchedule:
        """Получает расписание на неделю с учетом смещения"""
        week_info = self._get_week_info(week_offset)

        # Создаем расписание для каждого дня недели
        days: List[DaySchedule] = []
        target_week_days = self.days_by_week.get(week_info['week_number'], [])

        # Группируем дни по дням недели
        days_by_weekday: Dict[int, List[ScheduleDay]] = {}
        for day in target_week_days:
            weekday = day['weekday']
            if weekday not in days_by_weekday:
                days_by_weekday[weekday] = []
            days_by_weekday[weekday].append(day)

        # Для каждого дня недели (пн-вс)
        for day_offset in range(7):
            current_date = datetime.fromisoformat(
                week_info['start_date']) + timedelta(days=day_offset)
            weekday = day_offset + 1

            # Получаем пары на этот день
            day_pairs = days_by_weekday.get(weekday, [])

            # Сортируем пары по времени
            sorted_pairs = sorted(day_pairs, key=lambda x: x['timeFrom'])

            days.append(DaySchedule(
                date=current_date.isoformat(),
                weekday=weekday,
                pairs=sorted_pairs
            ))

        return WeekSchedule(
            week_info=week_info,
            days=days
        )

    def get_day_schedule(self, date: Optional[datetime] = None) -> DaySchedule:
        """Получает расписание на указанный день"""
        if date is None:
            date = datetime.now()

        # Получаем номер недели и день недели
        year, week_num, weekday = date.isocalendar()

        # Ищем пары на этот день
        week_days = self.days_by_week.get(week_num, [])
        day_pairs = [day for day in week_days if day['weekday'] == weekday]

        # Сортируем по времени
        sorted_pairs = sorted(day_pairs, key=lambda x: x['timeFrom'])

        return DaySchedule(
            date=date.isoformat(),
            weekday=weekday,
            pairs=sorted_pairs
        )

    def get_today_schedule(self) -> DaySchedule:
        """Получает расписание на сегодня"""
        return self.get_day_schedule()

    def get_tomorrow_schedule(self) -> DaySchedule:
        """Получает расписание на завтра"""
        tomorrow = datetime.now() + timedelta(days=1)
        return self.get_day_schedule(tomorrow)

    def get_available_weeks(self) -> List[int]:
        """Возвращает список доступных недель с расписанием"""
        return sorted(list(self.days_by_week.keys()))

    def get_all_pairs(self) -> List[ScheduleDay]:
        """Возвращает все пары расписания"""
        return self.sorted_days

    def get_pairs_by_type(self, pair_type: str) -> List[ScheduleDay]:
        """Возвращает пары по типу занятия"""
        return [day for day in self.sorted_days if day['type'] == pair_type]

    def get_pairs_by_weekday(self, weekday: int) -> List[ScheduleDay]:
        """Возвращает пары по дню недели"""
        return [day for day in self.sorted_days if day['weekday'] == weekday]

    def has_pairs_on_date(self, date: datetime) -> bool:
        """Проверяет, есть ли пары на указанную дату"""
        year, week_num, weekday = date.isocalendar()
        week_days = self.days_by_week.get(week_num, [])
        return any(day['weekday'] == weekday for day in week_days)
