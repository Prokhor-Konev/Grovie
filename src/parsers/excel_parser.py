import os
import re
import uuid
from typing import List, Dict
import xlrd
from xlrd.sheet import Sheet
from src.db.models import GroupUser, Group


class ExcelParser:
    def __init__(self, excel_path: str):
        self.excel_path = excel_path
        self.file_name = os.path.basename(excel_path)

    def parse_file(self) -> Dict:
        try:
            workbook = xlrd.open_workbook(
                self.excel_path, formatting_info=True)
            sheet_names = workbook.sheet_names()

            all_groups = []
            all_users = []

            for sheet_name in sheet_names:
                sheet = workbook.sheet_by_name(sheet_name)

                groups_in_sheet = self._find_groups(sheet)

                for group_info in groups_in_sheet:
                    group_name = group_info['name']
                    row = group_info['row']
                    col = group_info['col']

                    students = self._parse_students(
                        sheet, row, col, group_name)

                    if students:
                        group_uuid = str(uuid.uuid4())

                        for student in students:
                            user = GroupUser({
                                'uuid': str(uuid.uuid4()),
                                'name': student['name'],
                                'roles': ['STUDENT', *(['MANAGER'] if student['is_manager'] else [])],
                                'group_uuid': group_uuid
                            })
                            all_users.append(user)

                        group = Group({
                            'uuid': group_uuid,
                            'name': group_name,
                            'shedule_uuid': [],
                            'users_uuids': []
                        })
                        all_groups.append(group)
            workbook.release_resources()

            return {
                'file': self.file_name,
                'total_groups': len(all_groups),
                'total_users': len(all_users),
                'groups': all_groups,
                'users': all_users
            }

        except Exception as e:
            return {'error': str(e)}

    def _find_groups(self, sheet: Sheet) -> List[Dict]:
        """Находит группы в листе"""
        groups = []
        group_pattern = r'^[А-ЯA-Z0-9\-]{5,}$'

        for row_idx in range(sheet.nrows):
            for col_idx in range(sheet.ncols):
                cell_value = str(sheet.cell_value(row_idx, col_idx)).strip()

                if re.match(group_pattern, cell_value):
                    if self._validate_group_cell(sheet, row_idx, col_idx):
                        groups.append({
                            'name': cell_value,
                            'row': row_idx,
                            'col': col_idx
                        })

        return groups

    def _validate_group_cell(self, sheet: Sheet, row: int, col: int) -> bool:
        """Проверяет, что это действительно группа"""
        if row + 1 < sheet.nrows:
            for offset in range(1, 4):
                if row + offset < sheet.nrows:
                    # Фамилия под группой
                    last_name = str(sheet.cell_value(
                        row + offset, col)).strip()
                    # Имя справа от фамилии
                    first_name = str(sheet.cell_value(
                        row + offset, col + 1)).strip() if col + 1 < sheet.ncols else ""

                    if last_name and first_name and len(last_name) > 1 and len(first_name) > 1:
                        return True
        return False

    def _parse_students(self, sheet: Sheet, group_row: int, group_col: int, group_name: str) -> List[Dict]:
        """Парсит студентов под группой"""
        students = []
        row = group_row + 1

        while row < sheet.nrows:
            last_name = str(sheet.cell_value(row, group_col)).strip()
            first_name = str(sheet.cell_value(row, group_col + 1)
                             ).strip() if group_col + 1 < sheet.ncols else ""
            middle_name = str(sheet.cell_value(row, group_col + 2)
                              ).strip() if group_col + 2 < sheet.ncols else ""

            if not last_name and not first_name and not middle_name:
                break

            if last_name and first_name:
                is_manager = self._is_bold_font(sheet, row, group_col)
                name_parts = [last_name, first_name]
                if middle_name:
                    name_parts.append(middle_name)
                full_name = ' '.join(name_parts)
                students.append({
                    'name': full_name,
                    'is_manager': is_manager
                })
            row += 1
        return students

    def _is_bold_font(self, sheet: Sheet, row: int, col: int) -> bool:
        """Проверяет жирный шрифт через xlrd"""
        try:
            xf_index = sheet.cell_xf_index(row, col)
            xf = sheet.book.xf_list[xf_index]

            font_index = xf.font_index
            font = sheet.book.font_list[font_index]

            return font.bold == 1

        except Exception as e:
            cell_value = str(sheet.cell_value(row, col))

            # Простая эвристика: проверяем маркеры в тексте
            bold_indicators = [
                '**',  # **текст**
                'СТАРОСТА', 'СТАР',  # текстовые маркеры
                r'\*\*',  # регулярка для **
                '<b>'
            ]
            for indicator in bold_indicators:
                if indicator in cell_value.upper():
                    return True
            return False
