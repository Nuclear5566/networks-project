"""HTTP endpoints for accounts, groups and history (Student 2).

Wire into the app once (server/app.py, after the engine is created):
    app.include_router(engine.router)           # real engine only
They read the engine from request.app.state.engine.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from database.errors import (MessagingError, NotGroupMemberError, UnknownGroupError,
                             UnknownUserError, UserExistsError, ValidationError)

router = APIRouter(prefix="/api", tags=["messaging"])


class Credentials(BaseModel):
    username: str
    password: str


class GroupIn(BaseModel):
    name: str
    creator: str
    members: list[str]


def _svc(request: Request):
    return request.app.state.engine.service


def _http(exc: MessagingError) -> HTTPException:
    if isinstance(exc, UserExistsError):
        return HTTPException(409, "username already taken")
    if isinstance(exc, (UnknownUserError, UnknownGroupError)):
        return HTTPException(404, str(exc) or "not found")
    if isinstance(exc, NotGroupMemberError):
        return HTTPException(403, "not a member of this group")
    if isinstance(exc, ValidationError):
        return HTTPException(422, str(exc))
    return HTTPException(400, str(exc))


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request):
    try:
        return _svc(request).register_user(body.username, body.password)
    except MessagingError as exc:
        raise _http(exc)


@router.post("/login")
def login(body: Credentials, request: Request):
    user = _svc(request).authenticate_user(body.username, body.password)
    if user is None:
        raise HTTPException(401, "wrong username or password")
    return user


@router.get("/users")
def users(request: Request):
    return _svc(request).list_users()


@router.post("/groups", status_code=201)
def create_group(body: GroupIn, request: Request):
    try:
        return _svc(request).create_group(body.name, body.creator, body.members)
    except MessagingError as exc:
        raise _http(exc)


@router.get("/groups")
def my_groups(user: str, request: Request):
    return _svc(request).get_user_groups(user)


@router.get("/history")
def history(user: str, other: Optional[str] = None, group: Optional[str] = None,
            limit: Optional[int] = None, request: Request = None):
    """Full stored history for a new device: one-to-one (?user=&other=) or group (?user=&group=)."""
    svc = _svc(request)
    try:
        if group:
            return svc.get_group_history(group, user, limit)
        if other:
            return svc.get_conversation(user, other, limit)
    except MessagingError as exc:
        raise _http(exc)
    raise HTTPException(422, "pass either 'other' or 'group'")
