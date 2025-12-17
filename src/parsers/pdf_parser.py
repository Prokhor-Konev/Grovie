# src/parsers/pdf_parser.py
import os
import re
import uuid
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Tuple, Literal
import pdfplumber

from src.db import db
from src.db.models import Schedule as ScheduleModel

# --- Конфигурация / Регексы ---
TIME_PATTERN = re.compile(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})")
BRACKET_DATE_PATTERN = re.compile(r"\[([^\]]+)\]")
SINGLE_DATE_PATTERN = re.compile(r"(\d{1,2}\.\d{1,2})")
RANGE_DATE_PATTERN = re.compile(r"(\d{1,2}\.\d{1,2})\s*-\s*(\d{1,2}\.\d{1,2})")

MAIN_BUILDING_KEYWORDS = [
    "станкин", "с/з", "спортзал", "спорт", "зал", "сз", "стадион"
]

PROF_PATTERNS = [
    re.compile(r"([А-ЯЁ][а-яё]+(?:[-\s][А-ЯЁ][а-яё]+)?\s+[А-Я]\.[А-Я]\.)"),
    re.compile(r"([А-ЯЁ]\.[А-ЯЁ]\.\s*[А-ЯЁ][а-яё]+)"),
]

CLASSROOM_PATTERNS = [
    re.compile(r"(Фрезер\s*\d{1,4})", re.IGNORECASE),
    re.compile(r"(фрезер\s*\d{1,4})", re.IGNORECASE),
    re.compile(r"(\d{3,4}(?:\([^\)]+\))?)"),
    re.compile(r"(\d{3}/\d)"),
    re.compile(r"(Станкин\s*(?:С/З|С/з)?\s*\d*)", re.IGNORECASE),
]

SUBGROUP_PATTERNS = [
    (re.compile(r"\((?:А|A)\)"), "A"),
    (re.compile(r"\((?:Б|B)\)"), "B"),
    (re.compile(r"\bА\.\b"), "A"),
    (re.compile(r"\bБ\.\b"), "B"),
]

WEEKDAY_MAP = {
    'понедельник': 1, 'вторник': 2, 'среда': 3,
    'четверг': 4, 'пятница': 5, 'суббота': 6,
}

DEFAULT_TIME_SLOTS = [
    ('8:30', '10:10', 1),
    ('10:20', '12:00', 2),
    ('12:20', '14:00', 3),
    ('14:10', '15:50', 4),
    ('16:00', '17:40', 5),
    ('18:00', '19:30', 6),
    ('19:40', '21:10', 7),
    ('21:20', '22:50', 8),
]


# --- Вспомогательные функции ---
def iso_now_year():
    return datetime.now().year


def daterange_by_step(start: datetime, end: datetime, step_days: int = 7):
    cur = start
    while cur <= end:
        yield cur
        cur = cur + timedelta(days=step_days)


def normalize_day_text(text: str) -> str:
    if not text:
        return ""
    t = text.strip()
    t_clean = re.sub(r'[^А-Яа-яA-Za-z]', '', t)
    if len(t_clean) < 3:
        return ""
    t_low = t.lower()
    if t_low in WEEKDAY_MAP:
        return t_low
    t_rev = t[::-1].lower()
    if t_rev in WEEKDAY_MAP:
        return t_rev
    t_spaces_removed = t_low.replace(" ", "")
    if t_spaces_removed in WEEKDAY_MAP:
        return t_spaces_removed
    return t_low


def parse_date_token(token: str) -> Optional[datetime]:
    token = token.strip()
    m = SINGLE_DATE_PATTERN.search(token)
    if not m:
        return None
    try:
        daymonth = m.group(1)
        dt = datetime.strptime(daymonth, "%d.%m").replace(year=iso_now_year())
        return dt
    except ValueError:
        return None


def parse_date_range_token(token: str) -> Optional[Tuple[datetime, datetime]]:
    token = token.strip()
    m = RANGE_DATE_PATTERN.search(token)
    if not m:
        single = parse_date_token(token)
        if single:
            return (single, single)
        return None
    try:
        start = datetime.strptime(
            m.group(1), "%d.%m").replace(year=iso_now_year())
        end = datetime.strptime(
            m.group(2), "%d.%m").replace(year=iso_now_year())
        return (start, end)
    except ValueError:
        return None


def week_step_from_marker(text: str) -> int:
    t = text.lower()
    if "ч.н" in t or "ч.н." in t:
        return 14
    return 7


def find_professor(text: str) -> str:
    for p in PROF_PATTERNS:
        m = p.search(text)
        if m:
            return m.group(1).strip()
    return ""


def find_classroom(text: str) -> str:
    for p in CLASSROOM_PATTERNS:
        m = p.search(text)
        if m:
            return m.group(1).strip()
    return ""


def find_subgroup(text: str) -> Literal['ALL', 'A', 'B']:
    if not text:
        return 'ALL'
    up = text.upper()
    for pat, val in SUBGROUP_PATTERNS:
        if pat.search(up):
            return val
    return 'ALL'


def determine_type(text: str) -> Literal['LECTURE', 'SEMINAR', 'LAB', 'OTHER']:
    t = text.lower()
    if 'лекци' in t:
        return 'LECTURE'
    if 'семинар' in t:
        return 'SEMINAR'
    if 'лаборатор' in t or 'лаб' in t:
        return 'LAB'
    return 'OTHER'


def clean_subject(text: str) -> str:
    if not text:
        return ""
    s = text.strip()
    # remove known tails that should not be in name
    s = re.sub(r'\s*\.\s*$', '', s)  # trailing dot
    s = re.sub(r'/\d+', '', s)  # /5, /3
    s = re.sub(r'\([АБAВ]\)\.?', '', s)  # (А). (Б).
    s = re.sub(r'\s{2,}', ' ', s)
    s = s.strip(' .')
    return s


# --- Класс парсера ---
class PDFParser:
    def __init__(self, folder_path: str = "data/schedules"):
        self.folder_path = folder_path
        self.day_mapping = WEEKDAY_MAP.copy()
        self.default_time_slots = DEFAULT_TIME_SLOTS

    # === Утилиты, которые использует сервис ===
    def extract_group_info(self, filename: str) -> Tuple[str, str, str]:
        name = filename.replace('.pdf', '').replace('.PDF', '').strip()
        match = re.search(r'\((.*?)\)', name)
        if match:
            group_add = match.group(1).strip()
            base_name = re.sub(r'\(.*?\)', '', name).strip().strip('- ')
        else:
            group_add = ""
            base_name = name
        full_name = f"{base_name} ({group_add})" if group_add else base_name
        return base_name, group_add, full_name

    def get_group_uuid_by_base_name(self, base_name: str) -> Optional[str]:
        groups = db.list_groups()
        for g in groups:
            if g.get('name') == base_name:
                return g.get('uuid')
        for g in groups:
            if base_name in g.get('name', '') or g.get('name', '') in base_name:
                return g.get('uuid')
        return None

    # === Низкоуровневые парсеры ===
    def parse_date_range_tokens(self, token_text: str) -> List[Dict]:
        res: List[Dict] = []
        if not token_text:
            return res
        parts = [p.strip() for p in token_text.split(',') if p.strip()]
        for part in parts:
            step = week_step_from_marker(part)
            part_clean = re.sub(r'\bк\.н\.?\b', '', part, flags=re.IGNORECASE)
            part_clean = re.sub(r'\bч\.н\.?\b', '',
                                part_clean, flags=re.IGNORECASE)
            part_clean = part_clean.strip()
            dr = parse_date_range_token(part_clean)
            if dr:
                start, end = dr
                res.append({'start': start, 'end': end, 'step': step})
            else:
                single = parse_date_token(part_clean)
                if single:
                    res.append({'start': single, 'end': single, 'step': 7})
        return res

    def split_cell_by_pairs(self, cell_text: str) -> List[str]:
        if not cell_text or not cell_text.strip():
            return []
        text = cell_text.strip()
        matches = list(BRACKET_DATE_PATTERN.finditer(text))
        if not matches:
            parts = [p.strip() for p in re.split(r'\n{2,}', text) if p.strip()]
            if len(parts) > 1:
                return parts
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            # heuristic chunking if many short lines
            if len(lines) > 3:
                chunks = []
                chunk = []
                for i, line in enumerate(lines):
                    chunk.append(line)
                    if (i + 1) % 3 == 0:
                        chunks.append(' '.join(chunk))
                        chunk = []
                if chunk:
                    chunks.append(' '.join(chunk))
                return [c.strip() for c in chunks if c.strip()]
            return [text]
        parts = []
        prev = 0
        for i, m in enumerate(matches):
            start = m.start()
            block = text[prev:start].strip()
            if block:
                parts.append(block + " " + m.group(0))
            else:
                parts.append(m.group(0))
            prev = m.end()
        tail = text[prev:].strip()
        if tail:
            if parts:
                parts[-1] = parts[-1] + " " + tail
            else:
                parts.append(tail)
        parts = [p.strip() for p in parts if p.strip()]
        return parts

    def detect_building(self, text: str) -> Literal["MAIN", "FREZER", "ONLINE"]:
        t = (text or "").lower()
        if "фрезер" in t or "фрз" in t:
            return "FREZER"
        if any(k in t for k in MAIN_BUILDING_KEYWORDS):
            return "MAIN"
        if re.search(r"\b\d{3}\b|\b0\d{3}\b", t):
            return "MAIN"
        return "ONLINE"

    def parse_single_pair(self, text: str) -> Optional[Dict]:
        # robust parsing of a single block
        block = text.replace("\n", " ").strip()
        # remove garbage like /5, /3
        block = re.sub(r"/\S+", "", block)
        # collect date tokens
        date_matches = list(BRACKET_DATE_PATTERN.finditer(block))
        dates_token = ''
        if date_matches:
            dates_token = ', '.join([m.group(1) for m in date_matches])
        # remove date tokens for subject/prof parsing
        text_wo_dates = BRACKET_DATE_PATTERN.sub('', block).strip()

        # subgroup
        subgroup = find_subgroup(text_wo_dates)

        # professor
        professor = find_professor(text_wo_dates)
        if professor:
            # remove professor from text to avoid polluting subject
            text_wo_dates = text_wo_dates.replace(professor, '').strip()

        # classroom
        classroom = find_classroom(text_wo_dates)

        # type
        pair_type = determine_type(text_wo_dates)

        # subject: text before professor or before type keyword
        subj = text_wo_dates
        if professor:
            subj = text_wo_dates.split(professor)[0].strip()
        else:
            mtype = re.search(r'\b(лекци|семин|лаборат|лаб)\w*',
                              text_wo_dates, flags=re.IGNORECASE)
            if mtype:
                subj = text_wo_dates[:mtype.start()].strip()
        subj = clean_subject(subj)

        date_ranges = []
        if dates_token:
            date_ranges = self.parse_date_range(dates_token)

        return {
            'subject': subj,
            'professor': professor,
            'type': pair_type,
            'classroom': classroom,
            'dates': date_ranges,
            'raw': text,
            'subgroup': subgroup
        }

    def parse_date_range(self, token_text: str) -> List[Dict]:
        token_text = token_text.strip()
        if token_text.startswith('[') and token_text.endswith(']'):
            token_text = token_text[1:-1].strip()
        if not token_text:
            return []
        parts = [p.strip() for p in re.split(
            r',\s*(?![^\[]*\])', token_text) if p.strip()]
        out = []
        for part in parts:
            step = week_step_from_marker(part)
            clean = re.sub(r'\bк\.н\.?\b', '', part, flags=re.IGNORECASE)
            clean = re.sub(r'\bч\.н\.?\b', '', clean, flags=re.IGNORECASE)
            clean = clean.strip()
            dr = parse_date_range_token(clean)
            if dr:
                out.append({'start': dr[0], 'end': dr[1], 'step': step})
            else:
                sd = parse_date_token(clean)
                if sd:
                    out.append({'start': sd, 'end': sd, 'step': step})
        return out

    # === Основной разбор одного файла ===
    def parse_pdf_file(self, filepath: str) -> Optional[List[Dict]]:
        try:
            with pdfplumber.open(filepath) as pdf:
                if not pdf.pages:
                    return None
                page = pdf.pages[0]

                tables = page.extract_tables() or []
                if not tables:
                    tab = page.extract_table()
                    if tab:
                        tables = [tab]
                if not tables:
                    return None

                table = tables[0]
                header = table[0] if table else []
                times = []
                if header and len(header) > 1:
                    for h in header[1:]:
                        if not h:
                            times.append(None)
                            continue
                        m = TIME_PATTERN.search(str(h))
                        if m:
                            times.append((m.group(1), m.group(2)))
                        else:
                            times.append(None)
                use_default_times = all(
                    t is None for t in times) if times else True

                schedule_days: List[Dict] = []

                for row_idx, row in enumerate(table[1:], 1):
                    if not row or len(row) == 0:
                        continue
                    day_cell = row[0] if len(row) > 0 else ""
                    day_text = normalize_day_text(str(day_cell or ""))
                    weekday = self.day_mapping.get(day_text)
                    if weekday is None:
                        day_text_rev = normalize_day_text(
                            str(day_cell or "")[::-1])
                        weekday = self.day_mapping.get(day_text_rev)
                    if weekday is None:
                        continue

                    for col_idx in range(1, len(row)):
                        cell = row[col_idx] or ""
                        cell_text = str(cell).strip()
                        if not cell_text or cell_text.lower() == 'none':
                            continue

                        if not use_default_times and col_idx - 1 < len(times) and times[col_idx - 1]:
                            time_start_str, time_end_str = times[col_idx - 1]
                        else:
                            if col_idx - 1 < len(self.default_time_slots):
                                time_start_str, time_end_str, pair_num = self.default_time_slots[
                                    col_idx - 1]
                            else:
                                time_start_str, time_end_str, pair_num = self.default_time_slots[-1]
                        pair_num = col_idx if use_default_times else (
                            self.default_time_slots[col_idx - 1][2] if col_idx - 1 < len(self.default_time_slots) else col_idx)

                        pair_blocks = self.split_cell_by_pairs(cell_text)
                        for block in pair_blocks:
                            parsed = self.parse_single_pair(block)
                            if not parsed:
                                continue
                            dates_info = parsed.get('dates') or []
                            if not dates_info:
                                try:
                                    placeholder_date = datetime.now().date()
                                    time_from_dt = datetime.combine(
                                        placeholder_date, datetime.strptime(time_start_str, "%H:%M").time())
                                    time_to_dt = datetime.combine(
                                        placeholder_date, datetime.strptime(time_end_str, "%H:%M").time())
                                except Exception:
                                    time_from_dt = datetime.now()
                                    time_to_dt = datetime.now() + timedelta(hours=1)
                                schedule_days.append({
                                    'uuid': str(uuid.uuid4()),
                                    'pair_number': pair_num,
                                    'week_number': 0,
                                    'weekday': weekday,
                                    'timeFrom': time_from_dt.isoformat(),
                                    'timeTo': time_to_dt.isoformat(),
                                    'name': parsed.get('subject', ''),
                                    'type': parsed.get('type', 'OTHER'),
                                    'building': self._determine_building(parsed.get('classroom', '')),
                                    'classroom': parsed.get('classroom', ''),
                                    'professor': parsed.get('professor', ''),
                                    'subgroup': parsed.get('subgroup', 'ALL')
                                })
                                continue

                            for dr in dates_info:
                                start_dt = dr['start']
                                end_dt = dr['end']
                                step = dr['step']
                                for dt in daterange_by_step(start_dt, end_dt, step_days=step):
                                    try:
                                        time_from_dt = datetime.combine(
                                            dt.date(), datetime.strptime(time_start_str, "%H:%M").time())
                                        time_to_dt = datetime.combine(
                                            dt.date(), datetime.strptime(time_end_str, "%H:%M").time())
                                    except Exception:
                                        time_from_dt = datetime.combine(
                                            dt.date(), datetime.strptime("08:30", "%H:%M").time())
                                        time_to_dt = datetime.combine(
                                            dt.date(), datetime.strptime("10:10", "%H:%M").time())
                                    schedule_days.append({
                                        'uuid': str(uuid.uuid4()),
                                        'pair_number': pair_num,
                                        'week_number': dt.isocalendar()[1],
                                        'weekday': weekday,
                                        'timeFrom': time_from_dt.isoformat(),
                                        'timeTo': time_to_dt.isoformat(),
                                        'name': parsed.get('subject', ''),
                                        'type': parsed.get('type', 'OTHER'),
                                        'building': self._determine_building(parsed.get('classroom', '')),
                                        'classroom': parsed.get('classroom', ''),
                                        'professor': parsed.get('professor', ''),
                                        'subgroup': parsed.get('subgroup', 'ALL')
                                    })

                schedule_days_sorted = sorted(schedule_days, key=lambda x: (
                    x['week_number'], x['weekday'], x['timeFrom']))
                return schedule_days_sorted
        except Exception as e:
            print(f"[PDFParser] Ошибка при парсинге {filepath}: {e}")
            return None
        return None

    def _determine_building(self, classroom: str) -> Literal['MAIN', 'FREZER', 'ONLINE', 'OTHER']:
        if not classroom or classroom.strip() == "":
            return 'ONLINE'
        c = classroom.lower()
        if 'фрезер' in c:
            return 'FREZER'
        if re.match(r'^\d{3,4}', c):
            return 'MAIN'
        if 'станкин' in c or 'с/з' in c or 'актов' in c or 'стадион' in c or 'спорт' in c:
            return 'MAIN'
        return 'OTHER'

    def parse_all(self) -> List[ScheduleModel]:
        schedules: List[ScheduleModel] = []
        if not os.path.exists(self.folder_path):
            print(f"[PDFParser] Папка {self.folder_path} не найдена")
            return schedules
        pdf_files = [f for f in sorted(os.listdir(
            self.folder_path)) if f.lower().endswith('.pdf')]
        for fn in pdf_files:
            fp = os.path.join(self.folder_path, fn)
            print(f"[PDFParser] Обработка: {fn}")
            base_name, group_add, full_name = self.extract_group_info(fn)
            group_uuid = self.get_group_uuid_by_base_name(base_name)
            if not group_uuid:
                print(f"  ❌ Группа {base_name} не найдена в БД, пропуск")
                continue
            days = self.parse_pdf_file(fp)
            if not days:
                print(f"  ❌ Не удалось распарсить файл {fn}")
                continue
            schedule = {
                'uuid': str(uuid.uuid4()),
                'group_uuid': group_uuid,
                'group_name': base_name,
                'group_name_add': group_add,
                'full_name': full_name,
                'days': days
            }
            db.add_schedule(schedule)
            schedules.append(schedule)
            print(f"  ✅ Сохранено расписание ({len(days)} пар)")
        print(f"[PDFParser] Всего распарсено: {len(schedules)}")
        return schedules
