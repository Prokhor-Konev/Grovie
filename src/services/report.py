from calendar import month_name
from collections import defaultdict
from datetime import date, timedelta
from src.db import db
from src.db.models import User, Group


def get_students_of_group(group: Group) -> list[User]:
    users = db.load_db("users")
    return [u for u in users if u["uuid"] in group.get("users_uuids", [])]


SEMESTER_DAYS = 180


def period_start(period: str) -> date:
    today = date.today()
    if period == "week":
        return today - timedelta(days=7)
    if period == "month":
        return today - timedelta(days=30)
    return today - timedelta(days=SEMESTER_DAYS)


def build_schedule_day_index():
    index = {}
    for s in db.list_schedules():
        for d in s["days"]:
            index[d["uuid"]] = {
                "subject": d["name"],
                "weekday": d["weekday"],
                "week_number": d["week_number"]
            }
    return index


def build_report(chat_id: int, report_type: str, period: str, student_uuid=None):
    group = db.get_group_by_chat_id(chat_id)
    users = db.load_db("users")
    students = [
        u for u in users
        if u["uuid"] in group["users_uuids"]
           and (report_type == "group" or u["uuid"] == student_uuid)
    ]

    start = period_start(period)
    schedule_index = build_schedule_day_index()

    report_rows = []
    all_columns = set()
    subject_totals = defaultdict(lambda: defaultdict(lambda: [0, 0]))

    for student in students:
        attendance = db.get_attendance_days_by_user(student["uuid"])

        cells = defaultdict(lambda: [0, 0])
        overall = [0, 0]

        for a in attendance:
            d = date.fromisoformat(a["created_at"][:10])
            sd = schedule_index.get(a["schedule_day_uuid"])
            if not sd:
                continue

            # предметы считаем ВСЕГДА за семестр
            subject_totals[student["uuid"]][sd["subject"]][1] += 1
            if a["attended"]:
                subject_totals[student["uuid"]][sd["subject"]][0] += 1

            if d < start:
                continue

            if period == "week":
                key = d.isoformat()

            elif period == "month":
                week_start = d - timedelta(days=d.weekday())
                week_end = week_start + timedelta(days=6)
                key = f"{week_start.isoformat()} – {week_end.isoformat()}"

            else:
                key = month_name[d.month]

            cells[key][1] += 1
            overall[1] += 1
            if a["attended"]:
                cells[key][0] += 1
                overall[0] += 1

            all_columns.add(key)

        report_rows.append({
            "student": student,
            "cells": cells,
            "overall": overall,
            "subjects": subject_totals[student["uuid"]]
        })

    return {
        "group": group["name"],
        "columns": sorted(all_columns),
        "rows": report_rows,
        "period": period
    }


# from calendar import month_name
# from collections import defaultdict
# from datetime import date, timedelta
# from src.db import db
# from src.db.models import User, Group


# def get_students_of_group(group: Group) -> list[User]:
#     users = db.load_db("users")
#     return [u for u in users if u["uuid"] in group.get("users_uuids", [])]


# RU_MONTHS = {
#     1: "Январь", 2: "Февраль", 3: "Март",
#     4: "Апрель", 5: "Май", 6: "Июнь",
#     7: "Июль", 8: "Август", 9: "Сентябрь",
#     10: "Октябрь", 11: "Ноябрь", 12: "Декабрь",
# }


# def get_week_bounds(today: date):
#     start = today - timedelta(days=today.weekday())
#     end = start + timedelta(days=6)
#     return start, end


# def get_month_bounds(year: int, month: int):
#     start = date(year, month, 1)
#     if month == 12:
#         end = date(year + 1, 1, 1) - timedelta(days=1)
#     else:
#         end = date(year, month + 1, 1) - timedelta(days=1)
#     return start, end


# def build_schedule_calendar(group_uuid: str):
#     """
#     Возвращает:
#     {
#         date: [ { subject, schedule_day_uuid }, ... ]
#     }
#     """
#     calendar = defaultdict(list)

#     schedules = db.get_schedules_by_group_uuid(group_uuid)
#     for s in schedules:
#         for d in s["days"]:
#             start = date.fromisoformat(d["timeFrom"][:10])
#             end = date.fromisoformat(d["timeTo"][:10])

#             cur = start
#             while cur <= end:
#                 if cur.weekday() == d["weekday"]:
#                     calendar[cur].append({
#                         "uuid": d["uuid"],
#                         "subject": d["name"]
#                     })
#                 cur += timedelta(days=1)

#     return calendar


# def build_report(chat_id: int, report_type: str, period: str, student_uuid=None, month=None):
#     group = db.get_group_by_chat_id(chat_id)
#     users = db.load_db("users")

#     students = [
#         u for u in users
#         if u["uuid"] in group["users_uuids"]
#         and (report_type == "group" or u["uuid"] == student_uuid)
#     ]
#     students.sort(key=lambda u: (u.get("name") or u.get("username")))

#     calendar = build_schedule_calendar(group["uuid"])

#     today = date.today()
#     if period == "week":
#         start, end = get_week_bounds(today)
#     elif period == "month":
#         start, end = get_month_bounds(today.year, month)
#     else:
#         start = min(calendar)
#         end = max(calendar)

#     attendance_index = defaultdict(dict)
#     for u in students:
#         for a in db.get_attendance_days_by_user(u["uuid"]):
#             d = date.fromisoformat(a["created_at"][:10])
#             attendance_index[u["uuid"]][(
#                 d, a["schedule_day_uuid"])] = a["attended"]

#     rows = []

#     for idx, student in enumerate(students, 1):
#         cells = defaultdict(lambda: [0, 0])
#         overall = [0, 0]
#         subject_stats = defaultdict(lambda: [0, 0])

#         cur = start
#         while cur <= end:
#             lessons = calendar.get(cur, [])
#             for l in lessons:
#                 key = None
#                 if period == "week":
#                     key = cur.strftime("%d.%m.%Y")
#                 elif period == "month":
#                     ws = cur - timedelta(days=cur.weekday())
#                     we = ws + timedelta(days=6)
#                     key = f"{ws.strftime('%d.%m')} – {we.strftime('%d.%m')}"
#                 else:
#                     key = RU_MONTHS[cur.month]

#                 attended = attendance_index[student["uuid"]].get(
#                     (cur, l["uuid"]), False)

#                 cells[key][1] += 1
#                 overall[1] += 1
#                 subject_stats[l["subject"]][1] += 1

#                 if attended:
#                     cells[key][0] += 1
#                     overall[0] += 1
#                     subject_stats[l["subject"]][0] += 1

#             cur += timedelta(days=1)

#         rows.append({
#             "index": idx,
#             "student": student,
#             "cells": cells,
#             "overall": overall,
#             "subjects": subject_stats
#         })

#     return {
#         "group": group["name"],
#         "period": period,
#         "rows": rows
#     }
