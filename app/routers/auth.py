from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from typing import Annotated

from ..deps import DB, CurrentUser
from ..models import User
from ..schemas import RefreshIn, RegisterIn, TokenPair, UserOut
from ..security import DUMMY_HASH, TokenError, create_token, decode_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def issue_tokens(request: Request, user: User) -> TokenPair:
    s = request.app.state.settings
    return TokenPair(
        access_token=create_token(user.id, "access", s.jwt_secret, timedelta(minutes=s.access_ttl_minutes)),
        refresh_token=create_token(user.id, "refresh", s.jwt_secret, timedelta(days=s.refresh_ttl_days),
                                   version=user.token_version),
        expires_in=s.access_ttl_minutes * 60,
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, db: DB):
    user = User(email=data.email.lower(), name=data.name.strip(), password_hash=hash_password(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "email already registered") from None
    return user


@router.post("/login", response_model=TokenPair)
def login(request: Request, db: DB, form: Annotated[OAuth2PasswordRequestForm, Depends()]):
    """OAuth2 password flow, so the "Authorize" button in /docs works out of the box."""
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    # Always run the hash, even for unknown emails, to keep timing identical.
    ok = verify_password(form.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")
    return issue_tokens(request, user)


@router.post("/refresh", response_model=TokenPair)
def refresh(request: Request, data: RefreshIn, db: DB):
    try:
        payload = decode_token(data.refresh_token, request.app.state.settings.jwt_secret, "refresh")
    except TokenError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e)) from None
    user = db.get(User, int(payload["sub"]))
    if user is None or payload.get("ver") != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "refresh token revoked")
    return issue_tokens(request, user)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(user: CurrentUser, db: DB):
    """Invalidates every refresh token issued so far."""
    user.token_version += 1
    db.add(user)
    db.commit()


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user
