import os
import secrets
from collections import defaultdict, deque
from datetime import timedelta
from time import monotonic

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core import digest, fail
from app.db import AuthSession, Session, User, now
from app.schemas import PublicUser

router = APIRouter(prefix="/api/v1")
hasher = PasswordHasher()
attempts = defaultdict(deque)


def throttle(key, limit=30):
    entries = attempts[key]
    stamp = monotonic()
    while entries and entries[0] < stamp - 60:
        entries.popleft()
    if len(entries) >= limit:
        fail("RATE_LIMITED", "Слишком много запросов. Попробуйте через минуту", 429)
    entries.append(stamp)


async def database():
    async with Session() as db:
        async with db.begin():
            yield db


async def current(request: Request, db=Depends(database, scope="function")):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    try:
        payload = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])
        user = await db.get(User, payload["sub"])
        session = await db.get(AuthSession, payload["sid"])
        if not user or not session or session.revoked or session.expires_at <= now():
            raise ValueError()
        for namespace in ("organizer", "moderator"):
            if request.url.path.startswith("/api/v1/" + namespace + "/") and user.role != namespace:
                fail("FORBIDDEN", "Недостаточно прав", 403)
        return user
    except (jwt.InvalidTokenError, KeyError, ValueError):
        fail("UNAUTHORIZED", "Войдите в аккаунт", 401)


def roles(*allowed):
    async def check(user=Depends(current)):
        if user.role not in allowed:
            fail("FORBIDDEN", "Недостаточно прав", 403)
        return user

    return check


def user_data(user):
    return {k: getattr(user, k) for k in ["id", "login", "display_name", "role", "organization_id"]}


def check_origin(request):
    if request.headers.get("origin") not in (
        None,
        os.environ.get("PUBLIC_ORIGIN", "http://localhost:8080"),
    ):
        fail("FORBIDDEN", "Недопустимый источник запроса", 403)
    if request.headers.get("sec-fetch-site") == "cross-site":
        fail("FORBIDDEN", "Недопустимый источник запроса", 403)


async def issue(db, user, response):
    raw = secrets.token_urlsafe(48)
    session = AuthSession(
        user_id=user.id, refresh_hash=digest(raw), expires_at=now() + timedelta(days=7)
    )
    db.add(session)
    await db.flush()
    token = jwt.encode(
        {"sub": user.id, "sid": session.id, "exp": now() + timedelta(minutes=15)},
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )
    response.set_cookie(
        "refresh",
        raw,
        httponly=True,
        samesite="strict",
        secure=os.getenv("COOKIE_SECURE") == "true",
        max_age=604800,
        path="/api/v1/auth",
    )
    return {"access_token": token, "user": user_data(user)}


class Login(BaseModel):
    login: str = Field(max_length=100)
    password: str = Field(max_length=200)


@router.post("/auth/login")
async def login(
    body: Login,
    request: Request,
    response: Response,
    db=Depends(database, scope="function"),
):
    check_origin(request)
    throttle(("login-ip", request.client.host), 100)
    throttle(("login-account", request.client.host, body.login), 20)
    user = await db.scalar(select(User).where(User.login == body.login))
    try:
        if not user or not hasher.verify(user.password_hash, body.password):
            raise ValueError()
    except (VerificationError, ValueError):
        fail("UNAUTHORIZED", "Неверный логин или пароль", 401)
    return await issue(db, user, response)


@router.post("/auth/refresh")
async def refresh(request: Request, response: Response, db=Depends(database, scope="function")):
    check_origin(request)
    row = await db.scalar(
        select(AuthSession)
        .where(AuthSession.refresh_hash == digest(request.cookies.get("refresh", "")))
        .with_for_update()
    )
    if not row or row.revoked or row.expires_at <= now():
        fail("UNAUTHORIZED", "Сессия истекла", 401)
    row.revoked = True
    return await issue(db, await db.get(User, row.user_id), response)


@router.post("/auth/logout")
async def logout(request: Request, response: Response, db=Depends(database, scope="function")):
    check_origin(request)
    row = await db.scalar(
        select(AuthSession)
        .where(AuthSession.refresh_hash == digest(request.cookies.get("refresh", "")))
        .with_for_update()
    )
    if row:
        row.revoked = True
    response.delete_cookie("refresh", path="/api/v1/auth")
    return {"ok": True}


@router.get("/me", response_model=PublicUser)
async def me(user=Depends(current)):
    return user_data(user)
