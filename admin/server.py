"""Run with python -m admin.server. DB files live outside the source tree."""
import argparse
from contextlib import closing, contextmanager
from getpass import getpass
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import domain, notices, schema, security

ROOT = Path(__file__).resolve().parent
SITE = ROOT.parent / "docs"
LOCAL = {"localhost", "127.0.0.1", "::1", "testserver"}


@contextmanager
def database(path, *, write=False):
    db = sqlite3.connect(path, timeout=12)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def init_db(path, demo=False):
    target = Path(path).expanduser().resolve()
    if target.is_relative_to(ROOT.parent):
        raise ValueError("DB 위치는 소스 저장소 밖의 비공개 경로여야 합니다.")
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if target.exists() and not target.is_file():
        raise ValueError("데이터베이스 경로를 확인해 주세요.")
    if not target.exists():
        target.touch(mode=0o600, exist_ok=False)
    target.chmod(0o600)
    # Only this short-lived initialization connection may rebuild the parent table.
    # Keep all child rows and IDs, validate foreign keys before committing any DDL.
    with closing(sqlite3.connect(target, timeout=12)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA temp_store=MEMORY")
        legacy = schema.version(db) == 0 and db.execute("PRAGMA table_info(enrollments)").fetchone()
        db.execute("PRAGMA foreign_keys=OFF" if legacy else "PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS office_config(demo INTEGER NOT NULL)")
        current = db.execute("SELECT demo FROM office_config").fetchone()
        if current is None:
            db.execute("INSERT INTO office_config(demo) VALUES(?)", (int(demo),))
        elif bool(current["demo"]) != demo:
            raise ValueError("체험용 DB와 운영 DB를 분리해 주세요.")
        security.init_schema(db)
        notices.init_schema(db)
        domain.init_schema(db)


def create_user(path, username, password, name, role):
    if not username or len(username) > 80 or not name.strip() or role not in ("admin", "teacher"):
        raise ValueError("계정명, 표시 이름과 권한을 확인해 주세요.")
    salt, verifier = security.new_password(password)
    with database(path, write=True) as db:
        return db.execute("""
            INSERT INTO users(username,name,role,salt,verifier) VALUES(?,?,?,?,?)
        """, (username.strip().casefold(), name.strip(), role, salt, verifier)).lastrowid


def run_action(db, user, body, key):
    action, data = body.get("action"), body.get("data")
    if not isinstance(action, str) or not isinstance(data, dict):
        raise ValueError("입력 내용을 확인해 주세요.")
    if action.startswith("notice."):
        return notices.write(db, action, data, user)
    if action not in ("payment.add", "payment.adjust") or not key:
        return domain.mutate(db, action, data, user)
    if user["role"] != "admin":
        raise PermissionError("수납 권한이 필요합니다.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{8,100}", key):
        raise ValueError("수납 요청 번호를 확인해 주세요.")
    fingerprint = security.digest(json.dumps(body, sort_keys=True))
    previous = db.execute("SELECT * FROM action_keys WHERE user_id=? AND request_key=?",
                          (user["id"], key)).fetchone()
    if previous:
        if previous["fingerprint"] != fingerprint:
            raise ValueError("이미 다른 결제에 사용한 요청 번호입니다.")
        return json.loads(previous["result"])
    result = domain.mutate(db, action, data, user)
    db.execute("INSERT INTO action_keys VALUES(?,?,?,?)", (user["id"], key, fingerprint, json.dumps(result)))
    return result


def create_app(path, *, origin=None, preview_dir=None):
    path = Path(path).resolve(strict=True)
    with database(path) as db:
        if schema.version(db) != schema.VERSION:
            raise ValueError("업무실 DB 버전을 확인해 주세요. 이전 버전은 백업 후 init으로 변환해 주세요.")
        demo = bool(db.execute("SELECT demo FROM office_config").fetchone()[0])
    if origin:
        parsed = urlparse(origin)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or origin != "https://" + parsed.netloc:
            raise ValueError("운영 도메인은 경로 없는 HTTPS 주소로 지정해 주세요.")
    if demo and origin:
        raise ValueError("가상 환경은 로컬에서만 열 수 있습니다.")
    secure = bool(origin)
    cookie = "__Host-hana" if secure else "hana_dev"
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def headers(request, call_next):
        host = request.url.hostname
        current = str(request.base_url).rstrip("/")
        if (origin and current != origin) or (not origin and host not in LOCAL):
            return JSONResponse({"detail": "사용할 수 없는 주소입니다."}, status_code=400)
        if request.method == "POST":
            if request.headers.get("origin") != (origin or current):
                return JSONResponse({"detail": "요청 출처를 확인해 주세요."}, status_code=403)
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "JSON 요청이 필요합니다."}, status_code=415)
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 6 or int(length) > 65536:
                return JSONResponse({"detail": "요청 크기를 확인해 주세요."}, status_code=413)
        result = await call_next(request)
        result.headers.update({
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
                                       "form-action 'self'; frame-ancestors 'none'; img-src 'self' data:",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex, nofollow",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        })
        if secure:
            result.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path == "/api/public/notices":
            result.headers["Access-Control-Allow-Origin"] = "*"
        return result

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "입력 형식을 확인해 주세요."}, status_code=422)

    @app.exception_handler(sqlite3.Error)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "저장소를 확인하고 다시 시도해 주세요."}, status_code=503)

    @app.post("/api/login")
    def login(request: Request, response: Response, body: dict):
        username, password = body.get("username"), body.get("password")
        if not isinstance(username, str) or not isinstance(password, str) or len(username) > 80 or len(password) > 256:
            raise HTTPException(400, "아이디와 비밀번호를 확인해 주세요.")
        with database(path, write=True) as db:
            result = security.login(db, username.strip().casefold(), password, request.client.host)
            if result:
                old_session = security.digest(request.cookies.get(cookie, ""))
                db.execute("DELETE FROM auth_sessions WHERE digest=?", (old_session,))
        if not result:
            raise HTTPException(401, "아이디 또는 비밀번호가 일치하지 않습니다.")
        token, session = result
        response.set_cookie(cookie, token, httponly=True, secure=secure, samesite="strict",
                            max_age=security.SESSION_SECONDS)
        return session

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        with database(path, write=True) as db:
            security.authenticate(db, request, cookie)
            db.execute("DELETE FROM auth_sessions WHERE digest=?", (security.digest(request.cookies[cookie]),))
        response.delete_cookie(cookie, httponly=True, secure=secure, samesite="strict")
        return {"ok": True}

    @app.get("/api/session")
    def session(request: Request):
        with database(path, write=True) as db:
            return security.authenticate(db, request, cookie)

    @app.get("/api/state")
    def state(request: Request):
        with database(path, write=True) as db:
            user = security.authenticate(db, request, cookie)["user"]
            payload = domain.snapshot(db, user["role"])
            payload["demo"] = demo
            if user["role"] == "admin":
                payload["notices"] = [dict(row) for row in db.execute(
                    "SELECT * FROM public_notices ORDER BY date DESC,start,id")]
            return payload

    @app.post("/api/action")
    def action(request: Request, body: dict):
        try:
            with database(path, write=True) as db:
                user = security.authenticate(db, request, cookie)["user"]
                return run_action(db, user, body, request.headers.get("idempotency-key"))
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "중복되거나 잘못 연결된 자료입니다.") from exc

    @app.get("/api/public/notices")
    def public_data():
        with database(path) as db:
            db.execute("PRAGMA query_only=ON")
            return {"demo": demo, "notices": notices.approved(db)}

    @app.get("/")
    def office():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/static/logo.svg")
    def logo():
        return FileResponse(SITE / "assets" / "logo.svg")

    @app.get("/static/mark.svg")
    def mark():
        return FileResponse(SITE / "assets" / "favicon.svg")

    app.mount("/static", StaticFiles(directory=ROOT / "static"))
    app.mount("/public", StaticFiles(directory=SITE / "calendar", html=True, check_dir=False))
    if demo:
        app.mount("/preview", StaticFiles(directory=preview_dir or SITE, html=True))
    return app


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description="하나수학앤독서학원 관리자")
    parser.add_argument("--db", type=Path, required=True, help="저장소 밖의 비공개 SQLite 파일")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--demo", action="store_true", help="가상 검토용 전용 DB 생성")
    add = commands.add_parser("user")
    add.add_argument("username")
    add.add_argument("role", choices=["admin", "teacher"])
    add.add_argument("name")
    for command in ("disable", "password"):
        commands.add_parser(command).add_argument("username")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--origin", help="신뢰할 수 있는 TLS 역방향 프록시의 외부 HTTPS 주소")
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "init":
        init_db(args.db, demo=args.demo)
        return
    path = args.db.expanduser().resolve(strict=True)
    if args.command == "serve":
        uvicorn.run(create_app(path, origin=args.origin), host="127.0.0.1", port=args.port,
                    access_log=False, proxy_headers=bool(args.origin), forwarded_allow_ips="127.0.0.1")
        return
    if args.command == "disable":
        values = (0,)
        updates = "enabled=?"
    else:
        password = getpass("새 비밀번호 (12자 이상) ")
        if getpass("비밀번호 확인 ") != password:
            parser.error("비밀번호가 일치하지 않습니다.")
        if args.command == "user":
            create_user(path, args.username, password, args.name, args.role)
            return
        values = security.new_password(password)
        updates = "salt=?,verifier=?,enabled=1"
    with database(path, write=True) as db:
        key = args.username.strip().casefold()
        row = db.execute("SELECT id FROM users WHERE username=?", (key,)).fetchone()
        if not row:
            parser.error("사용자를 찾을 수 없습니다.")
        db.execute(f"UPDATE users SET {updates} WHERE id=?", (*values, row["id"]))
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (row["id"],))


if __name__ == "__main__":
    main()
