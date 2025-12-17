import os
from src.db import db
from src.db.models import GroupUser
from src.parsers import EduParser, ExcelParser
from typing import Dict, List


class GroupService:
    def __init__(self):
        self.edu_parser = EduParser()
        self.group_dir = 'data/groups'

    def download(self) -> Dict:
        """Скачать списки групп"""
        result = self.edu_parser.run(
            page_url='https://edu.stankin.ru/course/view.php?id=11557',
            keyword="Списки групп",
            file_extensions=['.xls', '.xlsx'],
            download_dir=self.group_dir,
            exclude_keywords=['Экзамен', 'аспирант', 'магистр']
        )
        return result

    def parse(self):
        excel_files = []
        for root, _, files in os.walk(self.group_dir):
            for file in files:
                if file.endswith(('.xls', '.xlsx')):
                    excel_files.append(os.path.join(root, file))

        all_groups = []
        all_users = []

        # Парсим каждый файл
        for file_path in excel_files:
            parser = ExcelParser(file_path)
            result = parser.parse_file()
            if 'error' not in result:
                all_groups.extend(result['groups'])
                all_users.extend(result['users'])

        db.save_db('groups', all_groups)
        db.save_db('group_users', all_users)

        self._create_simple_index(all_users)

    def _create_simple_index(self, users: List[GroupUser]):
        """Создает простой индекс для поиска по имени"""
        name_index: Dict[str, List[str]] = {}
        for user in users:
            name = user['name'].lower().strip()
            if name not in name_index:
                name_index[name] = []
            name_index[name].append(user['uuid'])
        db.save_db('name_index', name_index)
