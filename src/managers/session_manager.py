# src/utils/session_manager.py
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional
import uuid

SESSIONS_FILE = Path("data/sessions.json")


class SessionManager:
    @staticmethod
    def _ensure_file():
        if not SESSIONS_FILE.parent.exists():
            SESSIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not SESSIONS_FILE.exists():
            with open(SESSIONS_FILE, 'w') as f:
                json.dump({}, f)

    @staticmethod
    def create_geolocation_session(manager_chat_id: int, group_uuid: str) -> str:
        """Создает сессию геолокации"""
        SessionManager._ensure_file()

        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)

        session_id = str(uuid.uuid4())
        sessions[session_id] = {
            'type': 'geolocation',
            'manager_chat_id': manager_chat_id,
            'group_uuid': group_uuid,
            'manager_location': None,
            'student_locations': {},
            'created_at': datetime.now().isoformat(),
            'active': True
        }

        with open(SESSIONS_FILE, 'w') as f:
            json.dump(sessions, f, indent=2)

        return session_id

    @staticmethod
    def create_online_session(manager_chat_id: int, group_uuid: str) -> str:
        """Создает сессию онлайн-отметки"""
        SessionManager._ensure_file()

        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)

        session_id = str(uuid.uuid4())
        sessions[session_id] = {
            'type': 'online',
            'manager_chat_id': manager_chat_id,
            'group_uuid': group_uuid,
            'photos': {},
            'confirmations': {},
            'created_at': datetime.now().isoformat(),
            'active': True
        }

        with open(SESSIONS_FILE, 'w') as f:
            json.dump(sessions, f, indent=2)

        return session_id

    @staticmethod
    def get_session(session_id: str) -> Optional[Dict]:
        """Получает сессию по ID"""
        SessionManager._ensure_file()

        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)

        return sessions.get(session_id)

    @staticmethod
    def update_session(session_id: str, updates: Dict):
        """Обновляет сессию"""
        SessionManager._ensure_file()

        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)

        if session_id in sessions:
            sessions[session_id].update(updates)

            with open(SESSIONS_FILE, 'w') as f:
                json.dump(sessions, f, indent=2)

    @staticmethod
    def delete_session(session_id: str):
        """Удаляет сессию"""
        SessionManager._ensure_file()

        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)

        if session_id in sessions:
            del sessions[session_id]

            with open(SESSIONS_FILE, 'w') as f:
                json.dump(sessions, f, indent=2)

    @staticmethod
    def get_active_sessions_for_group(group_uuid: str, only_active: bool = True) -> Dict[str, Dict]:
        """Получает активные сессии для группы"""
        SessionManager._ensure_file()
        
        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)
        
        if only_active:
            return {sid: session for sid, session in sessions.items() 
                    if session.get('group_uuid') == group_uuid and session.get('active', False)}
        else:
            return {sid: session for sid, session in sessions.items() 
                    if session.get('group_uuid') == group_uuid}

    @staticmethod
    def cleanup_old_sessions(hours: int = 24):
        """Очищает старые сессии"""
        SessionManager._ensure_file()

        with open(SESSIONS_FILE, 'r') as f:
            sessions = json.load(f)

        cutoff = datetime.now().timestamp() - (hours * 3600)

        sessions_to_delete = []
        for session_id, session in sessions.items():
            created_at = datetime.fromisoformat(
                session.get('created_at', '2000-01-01'))
            if created_at.timestamp() < cutoff:
                sessions_to_delete.append(session_id)

        for session_id in sessions_to_delete:
            del sessions[session_id]

        with open(SESSIONS_FILE, 'w') as f:
            json.dump(sessions, f, indent=2)

        return len(sessions_to_delete)
