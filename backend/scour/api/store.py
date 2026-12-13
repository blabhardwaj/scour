import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from scour.db.session import upgrade


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def database(path: Path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialise(path):
    upgrade(path)


def password_digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1,
                          maxmem=192 * 1024 * 1024)


def matches(password, account):
    salt = account["salt"] if account else bytes(16)
    expected = account["password_hash"] if account else bytes(64)
    return secrets.compare_digest(password_digest(password, salt), expected) and account is not None


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()
