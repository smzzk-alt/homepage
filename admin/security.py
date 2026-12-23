"""Local staff accounts and opaque, revocable server-side sessions."""
from hashlib import sha256, scrypt
import secrets
import time

from fastapi import HTTPException
from .schema import execute_sql

SESSION_SECONDS = 8 * 60 * 60
IDLE_SECONDS = 45 * 60
WINDOW = 15 * 60


def init_schema(db):
    execute_sql(db, """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','teacher')),
            salt BLOB NOT NULL, verifier BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS auth_sessions (
            digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            csrf TEXT NOT NULL, expires INTEGER NOT NULL, last_seen INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS auth_limits (
            scope TEXT PRIMARY KEY, attempts INTEGER NOT NULL, until INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS action_keys (
            user_id INTEGER NOT NULL REFERENCES users(id), request_key TEXT NOT NULL,
            fingerprint TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(user_id,request_key)
        );
    """)


def password_hash(password, salt):
    return scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, dklen=64, maxmem=256*1024*1024)


def new_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("비밀번호는 12~256자로 입력해 주세요.")
    salt = secrets.token_bytes(16)
    return salt, password_hash(password, salt)


def digest(value):
    return sha256(value.encode()).hexdigest()


def login(db, username, password, remote):
    now = int(time.time())
    db.execute("DELETE FROM auth_limits WHERE until<=?", (now,))
    db.execute("DELETE FROM auth_sessions WHERE expires<=? OR last_seen<=?", (now, now - IDLE_SECONDS))
    scopes = ((digest("user:" + username), 6), (digest("client:" + remote), 30))
    for scope, limit in scopes:
        row = db.execute("SELECT attempts FROM auth_limits WHERE scope=?", (scope,)).fetchone()
        if row and row["attempts"] >= limit:
            raise HTTPException(429, "시도 횟수를 초과했습니다. 잠시 후 다시 시도해 주세요.")
    row = db.execute("SELECT * FROM users WHERE username=? AND enabled=1", (username,)).fetchone()
    candidate = password_hash(password, row["salt"] if row else bytes(16))
    if not row or not secrets.compare_digest(row["verifier"], candidate):
        for scope, _ in scopes:
            db.execute("""
                INSERT INTO auth_limits VALUES(?,1,?)
                ON CONFLICT(scope) DO UPDATE SET attempts=attempts+1
            """, (scope, now + WINDOW))
        return None
    db.execute("DELETE FROM auth_limits WHERE scope=?", (scopes[0][0],))
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    db.execute("INSERT INTO auth_sessions VALUES(?,?,?,?,?)",
               (digest(token), row["id"], csrf, now + SESSION_SECONDS, now))
    return token, {"user": {key: row[key] for key in ("id", "role", "name")}, "csrf": csrf}


def authenticate(db, request, cookie):
    token = request.cookies.get(cookie, "")
    key = digest(token)
    now = int(time.time())
    row = db.execute("""
        SELECT u.id,u.role,u.name,s.csrf,s.last_seen FROM users u
        JOIN auth_sessions s ON u.id=s.user_id
        WHERE s.digest=? AND s.expires>? AND s.last_seen>? AND u.enabled=1
    """, (key, now, now - IDLE_SECONDS)).fetchone()
    if not row:
        raise HTTPException(401, "로그인이 필요합니다.")
    if request.method == "POST":
        supplied = request.headers.get("x-csrf-token", "").encode()
        if not secrets.compare_digest(supplied, row["csrf"].encode()):
            raise HTTPException(403, "인증 정보를 새로 확인해 주세요.")
    if now - row["last_seen"] >= 60:
        db.execute("UPDATE auth_sessions SET last_seen=? WHERE digest=?", (now, key))
    return {"user": {field: row[field] for field in ("id", "role", "name")}, "csrf": row["csrf"]}
