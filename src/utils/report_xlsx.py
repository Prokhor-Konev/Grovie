from openpyxl import Workbook
from openpyxl.styles import Font, Alignment
from tempfile import NamedTemporaryFile


def percent(attended, total):
    return round(attended / total * 100, 1) if total else 0


def generate_xlsx(report: dict) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "Отчет"

    bold = Font(bold=True)
    rotate = Alignment(text_rotation=90, horizontal="center", vertical="center")

    columns = report["columns"]

    header = ["ФИО"] + columns + ["Общий %"]
    ws.append(header)

    for c in range(1, len(header) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = bold
        cell.alignment = rotate if c > 1 else Alignment(horizontal="center")

    row_i = 2
    subjects = set()

    for row in report["rows"]:
        s = row["student"]
        ws.cell(row=row_i, column=1, value=s.get("name") or s["username"]).font = bold

        col_i = 2
        for col in columns:
            a, t = row["cells"].get(col, (0, 0))
            ws.cell(row=row_i, column=col_i, value=f"{a}/{t}")
            col_i += 1

        oa, ot = row["overall"]
        ws.cell(row=row_i, column=col_i, value=percent(oa, ot))
        row_i += 1

        subjects |= row["subjects"].keys()

    ws.append([])
    ws.append(["Процент по предметам (за семестр)"])

    row_i = ws.max_row + 1
    ws.append(["ФИО"] + list(subjects))
    for c in range(1, len(subjects) + 2):
        ws.cell(row=row_i, column=c).font = bold

    row_i += 1
    for row in report["rows"]:
        ws.cell(row=row_i, column=1, value=row["student"].get("name") or row["student"]["username"])
        col_i = 2
        for subj in subjects:
            a, t = row["subjects"].get(subj, (0, 0))
            ws.cell(row=row_i, column=col_i, value=percent(a, t))
            col_i += 1
        row_i += 1

    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(len(str(c.value or "")) for c in col) + 2, 35
        )

    tmp = NamedTemporaryFile(delete=False, suffix=".xlsx")
    wb.save(tmp.name)
    return tmp.name



# from openpyxl import Workbook
# from openpyxl.styles import Font, Alignment
# from tempfile import NamedTemporaryFile


# def generate_xlsx(report: dict) -> str:
#     wb = Workbook()
#     ws = wb.active
#     ws.title = "Посещаемость"

#     bold = Font(bold=True)
#     rotate = Alignment(text_rotation=90, wrap_text=True, horizontal="center", vertical="center")

#     columns = sorted({k for r in report["rows"] for k in r["cells"]})

#     ws.append(["№", "ФИО"] + columns + ["Итого %"])

#     for c in range(1, ws.max_column + 1):
#         cell = ws.cell(row=1, column=c)
#         cell.font = bold
#         cell.alignment = rotate if c > 2 else Alignment(horizontal="center")

#     for r in report["rows"]:
#         row = [r["index"], r["student"].get("name") or r["student"]["username"]]
#         for col in columns:
#             a, t = r["cells"].get(col, (0, 0))
#             row.append(f"{a}/{t}")
#         ws.append(row)

#         oa, ot = r["overall"]
#         p_cell = ws.cell(row=ws.max_row, column=ws.max_column + 1)
#         p_cell.value = oa / ot if ot else 0
#         p_cell.number_format = "0%"

#     # ===== Предметы =====
#     subj_ws = wb.create_sheet("Предметы")
#     subj_ws.append(["№", "ФИО"] + list({s for r in report["rows"] for s in r["subjects"]}))
#     for c in range(1, subj_ws.max_column + 1):
#         subj_ws.cell(row=1, column=c).font = bold

#     for r in report["rows"]:
#         line = [r["index"], r["student"].get("name") or r["student"]["username"]]
#         for s in subj_ws[1][2:]:
#             a, t = r["subjects"].get(s.value, (0, 0))
#             line.append(a / t if t else 0)
#         subj_ws.append(line)
#         for c in range(3, subj_ws.max_column + 1):
#             subj_ws.cell(row=subj_ws.max_row, column=c).number_format = "0%"

#     for ws in wb.worksheets:
#         for col in ws.columns:
#             ws.column_dimensions[col[0].column_letter].width = min(
#                 max(len(str(c.value or "")) for c in col) + 2, 35
#             )

#     tmp = NamedTemporaryFile(delete=False, suffix=".xlsx")
#     wb.save(tmp.name)
#     return tmp.name
