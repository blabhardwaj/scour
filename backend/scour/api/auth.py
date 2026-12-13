import time

from fastapi import HTTPException, Request as HTTPRequest

from scour.api.store import database, token_digest

COOKIE = "scour_session"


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
