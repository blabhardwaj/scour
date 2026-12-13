import os
import re
import secrets
import sqlite3
import time
from uuid import uuid4

from fastapi import HTTPException, Request as HTTPRequest
from pydantic import BaseModel, ConfigDict, Field

from scour.api.store import database, matches, password_digest, token_digest

COOKIE = "scour_session"
SESSION_SECONDS = 7 * 86400


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class Registration(Login):
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=128)


def session_user(request: HTTPRequest):
    token = request.cookies.get(COOKIE, "")
    with database(request.app.state.database) as connection:
        row = connection.execute("""
            SELECT users.id, users.name, users.email FROM sessions
            JOIN users ON users.id=sessions.owner
            WHERE digest=? AND expires>?
        """, (token_digest(token), time.time())).fetchone()
    if row is None:
        raise HTTPException(401, "Sign in to open your workspace.")
    return dict(row)


def sign_in(request, response, account, connection):
    token = secrets.token_urlsafe(32)
    old = request.cookies.get(COOKIE, "")
    connection.execute("DELETE FROM sessions WHERE expires<=? OR digest=?",
                       (time.time(), token_digest(old)))
    connection.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                       (token_digest(token), account["id"], time.time() + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        samesite="strict", secure=os.getenv("SCOUR_SECURE_COOKIE") == "1")
    return {key: account[key] for key in ("id", "name", "email")}


def register_account(payload: Registration, request, response):
    email = payload.email.strip().casefold()
    name = payload.name.strip()
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter your name and a valid email address.")
    account = {"id": uuid4().hex, "name": name, "email": email}
    salt = secrets.token_bytes(16)
    digest = password_digest(payload.password, salt)
    try:
        with database(request.app.state.database) as connection:
            connection.execute("INSERT INTO users (id, name, email, salt, password_hash) VALUES (?, ?, ?, ?, ?)",
                               (account["id"], name, email, salt, digest))
            return sign_in(request, response, account, connection)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account already uses this email.") from None


def login_account(payload: Login, request, response):
    with database(request.app.state.database) as connection:
        account = connection.execute("SELECT * FROM users WHERE email=?",
                                     (payload.email.strip().casefold(),)).fetchone()
        if not matches(payload.password, account):
            raise HTTPException(401, "Email or password is incorrect.")
        return sign_in(request, response, account, connection)


def logout_account(request, response):
    with database(request.app.state.database) as connection:
        connection.execute("DELETE FROM sessions WHERE digest=?",
                           (token_digest(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
    return {"signed_out": True}
