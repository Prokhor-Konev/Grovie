from typing import TypedDict, List, Optional
from .user import Role

class GroupUser(TypedDict):
    uuid: str
    name: Optional[str]
    group_uuid: Optional[str]
    roles: List[Role]