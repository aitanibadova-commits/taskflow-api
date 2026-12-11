from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Membership, Project, Role, User
from .security import TokenError, decode_token

bearer = HTTPBearer(auto_error=False)


def get_db(request: Request) -> Iterator[Session]:
    yield from request.app.state.db.session()


DB = Annotated[Session, Depends(get_db)]


def current_user(
    request: Request,
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "not authenticated",
                                 headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    try:
        payload = decode_token(creds.credentials, request.app.state.settings.jwt_secret, "access")
    except TokenError as e:
        unauthorized.detail = str(e)
        raise unauthorized from None
    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def project_access(db: Session, project_id: int, user: User, minimum: Role) -> tuple[Project, Membership]:
    """Load a project the user belongs to, with at least the given role.

    Non-members get 404, not 403: that does not reveal which project ids exist.
    """
    m = db.scalar(select(Membership).where(Membership.project_id == project_id, Membership.user_id == user.id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    if m.role.level < minimum.level:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires {minimum.value} role or higher")
    return m.project, m
