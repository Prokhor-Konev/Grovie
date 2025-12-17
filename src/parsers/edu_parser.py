import os
import re
import shutil
from typing import List, Dict, Optional
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup, Tag


class EduParser:
    def __init__(self):
        self.base_url = "https://edu.stankin.ru"
        self.session = self._get_guest_session()

    def _get_guest_session(self) -> requests.Session:
        from src.services.auth import AuthService
        return AuthService.login_guest()

    def run(
        self,
        page_url: str,
        keyword: str,
        file_extensions: List[str],
        download_dir: str,
        exclude_keywords: Optional[List[str]] = None
    ) -> Dict:
        # DIRECTORY
        if os.path.exists(download_dir):
            shutil.rmtree(download_dir)
        os.makedirs(download_dir, exist_ok=True)

        # PAGE
        response = self.session.get(page_url)
        if response.status_code != 200:
            return {'error': f'HTTP {response.status_code}', 'downloaded': 0}
        soup = BeautifulSoup(response.text, 'html.parser')

        # BLOCKS
        all_blocks = []
        for element in soup.find_all(text=lambda t: t and keyword.lower() in t.lower()):
            for tag in ['ul', 'div']:
                parent = element.find_parent(tag)
                if parent and parent not in all_blocks:
                    all_blocks.append(parent)
                    break

        all_folders = []
        excluded_folders = 0

        for block in all_blocks:
            for link in block.find_all('a', href=lambda h: h and 'folder/view.php' in h):
                name = link.get_text(strip=True).replace('Папка', '').strip()

                if exclude_keywords:
                    name_lower = name.lower()
                    if any(exclude_word.lower() in name_lower for exclude_word in exclude_keywords):
                        excluded_folders += 1
                        continue

                url = urljoin(self.base_url, link['href'])
                all_folders.append({
                    'name': name,
                    'url': url
                })

        total_downloaded = 0
        skipped_files = 0

        for i, folder in enumerate(all_folders, 1):
            folder_resp = self.session.get(folder['url'])
            if folder_resp.status_code != 200:
                continue

            folder_soup = BeautifulSoup(folder_resp.text, 'html.parser')
            files_found = 0

            downloaded_files = set(os.listdir(download_dir))

            for link in folder_soup.find_all('a', href=True):
                href = link['href'].lower()

                for ext in file_extensions:
                    if ext in href:
                        original_filename = self._extract_filename(link, href)
                        if not original_filename:
                            continue

                        if original_filename in downloaded_files:
                            skipped_files += 1
                            continue

                        file_url = urljoin(folder['url'], link['href'])

                        if self._download_single_file(file_url, original_filename, download_dir):
                            files_found += 1
                            total_downloaded += 1
                            downloaded_files.add(original_filename)
                        break

        # RESULT
        result = {
            'blocks': len(all_blocks),
            'folders': len(all_folders),
            'downloaded': total_downloaded,
            'skipped': skipped_files,
            'excluded_folders': excluded_folders,
            'directory': os.path.abspath(download_dir)
        }

        if excluded_folders > 0:
            result['excluded_folders'] = excluded_folders

        return result

    def _extract_filename(self, link: Tag, href: str) -> Optional[str]:
        """Извлечь оригинальное имя файла из ссылки"""
        if link.get('title'):
            return link['title']

        fp_filename = link.find('span', class_='fp-filename')
        if fp_filename:
            return fp_filename.get_text(strip=True)

        link_text = link.get_text(strip=True)
        if link_text and '.' in link_text and any(ext in link_text.lower() for ext in ['.xls', '.xlsx', '.pdf']):
            return link_text

        import re
        filename_match = re.search(
            r'/([^/?#]+\.(?:xls|xlsx|pdf))', href, re.IGNORECASE)
        if filename_match:
            from urllib.parse import unquote
            filename = unquote(filename_match.group(1))
            if '?' in filename:
                filename = filename.split('?')[0]
            return filename

        return None

    def _download_single_file(self, url: str, filename: str, download_dir: str) -> bool:
        """Скачать файл с оригинальным именем"""
        try:
            safe_filename = self._sanitize_filename(filename)
            file_path = os.path.join(download_dir, safe_filename)

            response = self.session.get(url, stream=True, timeout=30)
            if response.status_code != 200:
                return False

            with open(file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

            if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                return True
            else:
                os.remove(file_path)
                return False

        except Exception as e:
            return False

    def _sanitize_filename(self, filename: str) -> str:
        """Очистить имя файла от недопустимых символов"""
        invalid_chars = r'[<>:"/\\|?*\x00-\x1F]'
        sanitized = re.sub(invalid_chars, '_', filename)
        sanitized = sanitized.strip('. ')
        if not sanitized:
            import time
            sanitized = f"file_{int(time.time())}"

        return sanitized
