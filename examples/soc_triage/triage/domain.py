from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Alert:
    tenant: str
    event_id: str
    severity: str
    asset: str


class Queue(Enum):
    URGENT = 'urgent'
    REVIEW = 'manual review'
    STANDARD = 'standard'


def route(severity: str, critical: bool | None) -> Queue:
    if severity == 'high' or critical is True:
        return Queue.URGENT
    if severity == 'low' and critical is False:
        return Queue.STANDARD
    return Queue.REVIEW
