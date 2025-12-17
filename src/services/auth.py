import re
import html
import requests
from typing import Tuple, TypedDict, Optional
from src.db import get_user
from src.db.models import User


class LoginResponse(TypedDict):
    error: bool
    reason: Optional[str]
    name: Optional[str]
    email: Optional[str]


class AuthService:
    def __init__(self):
        self.base_url = 'https://edu.stankin.ru'
        self.session = requests.Session()
        self.session.headers.update({
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'accept-encoding': 'gzip, deflate, br, zstd',
            'accept-language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
            'cache-control': 'max-age=0',
            'origin': 'https://edu.stankin.ru',
            'priority': 'u=0, i',
            'referer': 'https://edu.stankin.ru/',
            'sec-ch-ua': '"Google Chrome";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
            'sec-ch-ua-mobile': '?1',
            'sec-ch-ua-platform': '"Android"',
            'sec-fetch-dest': 'document',
            'sec-fetch-mode': 'navigate',
            'sec-fetch-site': 'same-origin',
            'sec-fetch-user': '?1',
            'upgrade-insecure-requests': '1',
            'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36',
        })

    @staticmethod
    def check_auth(chat_id: int) -> Tuple[bool, Optional[User]]:
        user = get_user(chat_id)
        if user is None or not user['authorized']:
            return (False, None)
        return (True, user)

    def get_logintoken(self) -> str | None:
        url = f'{self.base_url}/login/index.php'
        login_page = self.session.get(url)
        if login_page.status_code != 200:
            return None
        pattern = r'<input[^>]*name="logintoken"[^>]*value="([^"]+)"'
        match = re.search(pattern, login_page.text)
        if match is None or match.group(1) is None:
            return None
        return match.group(1)

    def parse_profile(self, profile_text: str) -> Tuple[str | None, str | None]:
        name = re.search(
            r'page-header-headings.*?<h1>(.*?)</h1>', profile_text, re.DOTALL)
        name = html.unescape(name.group(1).strip()) if name else None

        email_block_match = re.search(
            r'<li[^>]*class="contentnode"[^>]*>.*?Адрес электронной почты.*?</li>',
            profile_text,
            re.DOTALL | re.IGNORECASE
        )

        if email_block_match:
            email_block = email_block_match.group(0)
            a_text_match = re.search(
                r'<a[^>]*>(.*?)</a>', email_block, re.DOTALL)
            if a_text_match:
                email = html.unescape(a_text_match.group(1).strip())

        return (name, email)

    async def login(self, login: str, password: str) -> LoginResponse:
        # LOGINTOKEN
        logintoken = self.get_logintoken()
        if logintoken is None:
            return {
                'error': True,
                'reason': 'Ошибка получения данных'
            }

        # LOGIN
        form_data = {
            'username': login,
            'password': password,
            'logintoken': logintoken,
            'anchor': ' '
        }
        url = f'{self.base_url}/login/index.php'
        headers = {
            'referer': url,
            'content-type': 'application/x-www-form-urlencoded'
        }
        login_attempt = self.session.post(
            url,
            data=form_data,
            allow_redirects=True,
            headers=headers
        )
        if 'Неверный логин или пароль' in login_attempt.text:
            return {
                'error': True,
                'reason': 'Неверный логин или пароль'
            }

        # INFO
        pattern = r'\"sesskey\":"([^"]+)"'
        match = re.search(pattern, login_attempt.text)
        if match is None or not match.group(1):
            return (False, 'Ошибка получения данных')
        url = f'{self.base_url}/user/profile.php'
        profile_page = self.session.get(url)
        name, email = self.parse_profile(profile_page.text)
        if name is None or email is None:
            return {
                'error': True,
                'reason': 'Ошибка получения данных'
            }
        
        return {
            'error': False,
            'name': name,
            'email': email
        }

    def login_guest() -> requests.Session | None:
        auth = AuthService()
        # LOGINTOKEN
        logintoken = auth.get_logintoken()
        if logintoken is None:
            return

        # LOGIN
        form_data = {
            'username': 'guest',
            'password': 'guest',
            'logintoken': logintoken,
            'anchor': ' '
        }
        url = f'{auth.base_url}/login/index.php'
        headers = {
            'referer': url,
            'content-type': 'application/x-www-form-urlencoded'
        }
        login_attempt = auth.session.post(
            url,
            data=form_data,
            allow_redirects=True,
            headers=headers
        )
        if 'Неверный логин или пароль' in login_attempt.text:
            return
        return auth.session
