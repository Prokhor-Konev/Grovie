from typing import TypedDict, List, Optional, Literal

# Определяем все возможные роли
Role = Literal['STUDENT', 'MANAGER', 'PROFESSOR', 'ADMIN']

class User(TypedDict):
    uuid: str
    chat_id: Optional[int]
    authorized: bool
    name: Optional[str]
    username: Optional[str]
    email: Optional[str]
    group_uuid: Optional[str]
    roles: List[Role]
    attendance_uuid: Optional[str]