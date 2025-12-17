from typing import TypedDict, List

class Group(TypedDict):
    uuid: str
    name: str
    schedule_uuid: List[str]
    users_uuids: List[str]
