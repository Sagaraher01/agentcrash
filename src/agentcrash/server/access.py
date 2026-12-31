"""Who may see which scan."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from agentcrash.server.models import Role, Scan, User


def find_scan(session: Session, scan_id: uuid.UUID, user: User) -> Scan:
    scan = session.get(Scan, scan_id)
    # The same answer for "missing" and "not yours", so IDs of other users are not confirmed.
    if scan is None or (scan.owner_id != user.id and user.role != Role.REVIEWER):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found")
    return scan
