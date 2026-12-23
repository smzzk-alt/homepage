"""Public information is authored separately, never derived from private sessions."""
from datetime import datetime
from zoneinfo import ZoneInfo

from .scheduling import day, hour
from .schema import execute_sql

KINDS = ("thinking", "math", "reading", "consultation", "holiday")
SELECTED = "kind,date,start,end"


def init_schema(db):
    execute_sql(db, """
        CREATE TABLE IF NOT EXISTS public_notices (
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, date TEXT NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('draft','approved','withdrawn'))
        );
        CREATE TABLE IF NOT EXISTS public_audit (
            id INTEGER PRIMARY KEY, notice_id INTEGER REFERENCES public_notices,
            action TEXT NOT NULL, actor_id INTEGER REFERENCES users(id),
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)


def write(db, action, data, user):
    if user["role"] != "admin":
        raise PermissionError("관리자만 공개 일정을 변경할 수 있습니다.")
    notice_id = data.get("id")
    if notice_id is not None:
        if type(notice_id) is not int or not 0 < notice_id < 2**63:
            raise ValueError("안내 번호를 확인해 주세요.")
        row = db.execute("SELECT * FROM public_notices WHERE id=?", (notice_id,)).fetchone()
        if not row:
            raise ValueError("일정을 찾을 수 없습니다.")
    if action == "notice.save":
        if data.keys() - {"id", "kind", "date", "start", "end"} or data.get("kind") not in KINDS:
            raise ValueError("정해진 종류와 일정만 공개할 수 있습니다.")
        kind = data["kind"]
        date = day(data.get("date"))
        start = end = ""
        if kind != "holiday":
            start, end = hour(data.get("start")), hour(data.get("end"))
            if start >= end:
                raise ValueError("종료 시간을 확인해 주세요.")
        if notice_id is None:
            notice_id = db.execute("""
                INSERT INTO public_notices(kind,date,start,end,status) VALUES(?,?,?,?,'draft')
            """, (kind, date, start, end)).lastrowid
        else:
            db.execute("""
                UPDATE public_notices SET kind=?,date=?,start=?,end=?,status='draft' WHERE id=?
            """, (kind, date, start, end, notice_id))
    elif notice_id and action in ("notice.approve", "notice.withdraw"):
        if action == "notice.approve":
            if data.get("reviewed") is not True or row["status"] != "draft":
                raise ValueError("초안에서 공개할 날짜와 종류를 확인해 주세요.")
            if data.get("schedule") != {key: row[key] for key in SELECTED.split(",")}:
                raise ValueError("검토한 일정과 최신 초안이 다릅니다. 새로 고침 후 다시 검토해 주세요.")
            status = "approved"
        else:
            status = "withdrawn"
        db.execute("UPDATE public_notices SET status=? WHERE id=?", (status, notice_id))
    else:
        raise ValueError("공개 안내 요청을 확인해 주세요.")
    db.execute("INSERT INTO public_audit(notice_id,action,actor_id) VALUES(?,?,?)",
               (notice_id, action, user["id"]))
    return {"id": notice_id}


def approved(db):
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    records = db.execute(f"""
        SELECT DISTINCT {SELECTED} FROM public_notices
        WHERE status='approved' AND date>=? ORDER BY date,start,kind LIMIT 50
    """, (today,))
    return [dict(row) for row in records if row["kind"] in KINDS]
