"""Private academy records. The caller owns each write transaction."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import re
import sqlite3

if __package__:
    from . import scheduling as _sched
else:
    import scheduling as _sched

__all__ = ["init_schema", "snapshot", "mutate"]

# Table and field names interpolated into SQL always come from this closed schema.
_FORMS = {
    "student.save": ("students", "name grade guardian_phone"),
    "teacher.save": ("teachers", "name"),
    "room.save": ("rooms", "name"),
    "class.save": ("classes", "name subject level"),
    "enrollment.save": ("enrollments", "student_id class_id monthly_fee start_date end_date"),
    "session.save": ("sessions", "class_id teacher_id room_id date start end capacity kind"),
    "book.save": ("books", "title"),
    "unit.save": ("units", "book_id title"),
    "progress.save": ("progress", "enrollment_id unit_id date achievement homework next_plan"),
    "invoice.save": ("invoices", "enrollment_id month amount"),
}
_TEACHER_WRITES = {"progress.save", "attendance.save", "absence.report"}
_DEFAULTS = {"end_date": None, "guardian_phone": "", "monthly_fee": 0, "homework": "", "next_plan": "", "achievement": ""}
_INVOICE = """
 SELECT i.*,COALESCE(p.paid,0) AS paid,i.amount-COALESCE(p.paid,0) AS balance,
  CASE WHEN COALESCE(p.paid,0)=i.amount THEN 'paid'
       WHEN COALESCE(p.paid,0)=0 THEN 'unpaid' ELSE 'partial' END AS status
 FROM invoices i LEFT JOIN (SELECT p.invoice_id,SUM(p.amount-COALESCE(a.adjusted,0)) AS paid FROM payments p
   LEFT JOIN (SELECT payment_id,SUM(amount) AS adjusted FROM payment_adjustments GROUP BY payment_id) a ON a.payment_id=p.id
   GROUP BY p.invoice_id) p
 ON p.invoice_id=i.id
"""


def init_schema(db):
    existing = {row[1] for row in db.execute("PRAGMA table_info(enrollments)")}
    if existing and "end_date" not in existing:
        db.execute("ALTER TABLE enrollments ADD COLUMN end_date TEXT")
    if existing and "start_date" not in existing:
        db.execute("ALTER TABLE enrollments ADD COLUMN start_date TEXT NOT NULL DEFAULT '0001-01-01'")
    db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))


def _rows(db, sql):
    return [dict(row) for row in db.execute(sql)]


def snapshot(db, role):
    if role not in ("admin", "teacher"):
        raise PermissionError("업무 자료 열람 권한이 없습니다.")
    state = {}
    for table, _ in _FORMS.values():
        if table == "invoices":
            continue
        fields = "*"
        if role == "teacher":
            if table == "students":
                fields = "id,name,grade"
            elif table == "enrollments":
                fields = "id,student_id,class_id,start_date,end_date"
        state[table] = _rows(db, f"SELECT {fields} FROM {table} ORDER BY id")
    if role == "admin":
        state["invoices"] = _rows(db, _INVOICE + " ORDER BY i.id")
        state["payments"] = _rows(db, "SELECT * FROM payments ORDER BY id")
        state["payment_adjustments"] = _rows(db, "SELECT * FROM payment_adjustments ORDER BY id")
    state["record_revisions"] = _rows(db, "SELECT * FROM record_revisions ORDER BY id")
    for revision in state["record_revisions"]:
        revision["previous"] = json.loads(revision["previous"])
    state["attendance"] = _rows(db, "SELECT * FROM attendance ORDER BY id")
    state["makeups"] = _rows(db, "SELECT * FROM makeups ORDER BY id")
    state["history"] = _rows(db, "SELECT * FROM history ORDER BY id")
    state["absences"] = _rows(db, """
        SELECT a.*,CASE WHEN EXISTS(SELECT 1 FROM makeups m WHERE m.absence_id=a.id AND m.status='confirmed')
          THEN 'confirmed' ELSE 'pending' END AS status FROM absences a ORDER BY id
    """)
    for row in state["absences"]:
        for field in ("channels", "availability"):
            row[field] = json.loads(row[field])
    return state


def _integer(value, minimum=1):
    if type(value) is int:
        number = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}", value):
        number = int(value)
    else:
        raise ValueError("번호·금액·정원은 정수로 입력해 주세요.")
    if not minimum <= number <= 999_999_999_999:
        raise ValueError("번호·금액·정원의 허용 범위를 확인해 주세요.")
    return number


def _field(key, value):
    if key.endswith("_id") or key == "capacity":
        return _integer(value)
    if key in ("monthly_fee", "amount"):
        return _integer(value, 0)
    if key == "end_date":
        return None if value in (None, "") else _sched.day(value)
    if key in ("date","start_date"):
        return _sched.day(value)
    if key in ("start", "end"):
        return _sched.hour(value)
    if key == "month":
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[012])", value):
            raise ValueError("청구 월은 YYYY-MM으로 입력해 주세요.")
        _sched.day(value + "-01")
        return value
    if key == "kind" and value not in ("regular", "extra"):
        raise ValueError("회차 유형을 선택해 주세요.")
    if key == "achievement" and type(value) in (int, float):
        value = str(value)
    if not isinstance(value, str) or len(value) > 3000:
        raise ValueError("입력 내용을 확인해 주세요.")
    if not value.strip() and key not in _DEFAULTS:
        raise ValueError("필수 항목을 입력해 주세요.")
    return value.strip()


def _one(db, table, row_id):
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
    if not row:
        raise ValueError("선택한 항목을 찾을 수 없습니다.")
    return dict(row)


def _protect_edit(db, table, old, values):
    changes = {k for k,v in values.items() if old[k] != v}
    rid = old["id"]
    if table == "invoices":
        paid = db.execute(_INVOICE + " WHERE i.id=?", (rid,)).fetchone()["paid"]
        has_payments = db.execute("SELECT 1 FROM payments WHERE invoice_id=? LIMIT 1", (rid,)).fetchone()
        if has_payments and changes & {"enrollment_id", "month"}:
            raise ValueError("수납 원본과 연결된 월·학생을 변경할 수 없습니다.")
        if values["amount"] < paid:
            raise ValueError("납부 내역이 있는 청구의 대상·월 또는 납부액 미만의 금액은 변경할 수 없습니다.")
    if table == "enrollments" and changes & {"start_date","end_date"}:
        start, end = values["start_date"], values["end_date"] or "9999-12-31"
        conflict = db.execute("""
            SELECT 1 FROM attendance a JOIN sessions s ON s.id=a.session_id
              WHERE a.enrollment_id=:id AND s.date NOT BETWEEN :start AND :end
            UNION ALL SELECT 1 FROM makeups m JOIN absences a ON a.id=m.absence_id JOIN sessions s ON s.id=m.session_id
              WHERE a.enrollment_id=:id AND m.status='confirmed' AND s.date NOT BETWEEN :start AND :end
            UNION ALL SELECT 1 FROM progress WHERE enrollment_id=:id AND date NOT BETWEEN :start AND :end
            UNION ALL SELECT 1 FROM invoices WHERE enrollment_id=:id
              AND month NOT BETWEEN substr(:start,1,7) AND substr(:end,1,7) LIMIT 1
        """, {"id":rid,"start":start,"end":end}).fetchone()
        if conflict:
            raise ValueError("수강 기간을 벗어나는 출결·보강·진도·청구 기록을 확인해 주세요.")
    if table == "enrollments" and changes & {"student_id", "class_id"}:
        for related in ("invoices", "progress", "attendance", "absences"):
            if db.execute(f"SELECT 1 FROM {related} WHERE enrollment_id=? LIMIT 1", (rid,)).fetchone():
                raise ValueError("업무 기록이 연결된 수강의 학생·반을 변경할 수 없습니다.")
    if table == "sessions" and changes - {"capacity"}:
        bound = db.execute("""SELECT 1 FROM attendance WHERE session_id=?
            UNION ALL SELECT 1 FROM makeups WHERE session_id=? LIMIT 1""", (rid,rid)).fetchone()
        if bound:
            raise ValueError("출결·보강 기록이 연결된 회차의 일정이나 대상을 변경할 수 없습니다.")
    if table == "classes" and changes & {"subject", "level"}:
        if db.execute("""SELECT 1 FROM makeups m JOIN absences a ON a.id=m.absence_id
            JOIN sessions s ON s.id=m.session_id JOIN enrollments e ON e.id=a.enrollment_id
            WHERE m.status='confirmed' AND (s.class_id=? OR e.class_id=?) LIMIT 1""", (rid,rid)).fetchone():
            raise ValueError("보강이 확정된 반의 과목·수준은 예약을 변경한 뒤 수정해 주세요.")


def _save(db, action, d, user):
    table, spec = _FORMS[action]
    fields = spec.split()
    old = _one(db, table, _integer(d["id"])) if d.get("id") is not None else {}
    data = {**_DEFAULTS, **old, **d}
    if table == "enrollments" and "start_date" not in data:
        data["start_date"] = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    if table == "invoices" and "amount" not in data:
        data["amount"] = _one(db, "enrollments", _integer(data.get("enrollment_id")))["monthly_fee"]
    values = {k:_field(k, data.get(k)) for k in fields}
    if table == "enrollments" and values["end_date"] and values["start_date"] > values["end_date"]:
        raise ValueError("첫 수강일과 마지막 수강일의 순서를 확인해 주세요.")
    if table in ("progress","invoices"):
        enrollment = _one(db, "enrollments", values["enrollment_id"])
        start, end = enrollment["start_date"], enrollment["end_date"] or "9999-12-31"
        if ((table == "progress" and not start <= values["date"] <= end)
                or (table == "invoices" and not start[:7] <= values["month"] <= end[:7])):
            raise ValueError("수강 기간을 벗어나는 진도나 청구는 등록할 수 없습니다.")
    if table == "sessions" and values["start"] >= values["end"]:
        raise ValueError("종료 시각은 시작 시각보다 늦어야 합니다.")
    if old:
        _protect_edit(db, table, old, values)
        if table == "progress" and any(old[k] != v for k,v in values.items()):
            db.execute("INSERT INTO record_revisions(record_type,record_id,previous,actor_id) VALUES(?,?,?,?)",
                       ("progress",old["id"],json.dumps(old,ensure_ascii=False),user["id"]))
        sql_fields = ",".join(k+"=?" for k in fields)
        rid = old["id"]
        db.execute(f"UPDATE {table} SET {sql_fields} WHERE id=?", (*values.values(), rid))
    else:
        placeholders = ",".join("?" for _ in fields)
        rid = db.execute(f"INSERT INTO {table}({','.join(fields)}) VALUES({placeholders})",
                         tuple(values.values())).lastrowid
    if table in ("sessions", "enrollments"):
        _sched.validate(db)
    return {"id": rid}


def _pay(db, d):
    iid, amount, day = _integer(d.get("invoice_id")), _integer(d.get("amount")), _sched.day(d.get("date"))
    invoice = db.execute(_INVOICE + " WHERE i.id=?", (iid,)).fetchone()
    if not invoice or amount > invoice["balance"]:
        raise ValueError("청구 내역과 남은 납부 금액을 확인해 주세요.")
    pid = db.execute("INSERT INTO payments(invoice_id,amount,date) VALUES(?,?,?)", (iid,amount,day)).lastrowid
    return {"id": pid}


def mutate(db, action, data, user):
    if not isinstance(data, dict) or not isinstance(action, str):
        raise ValueError("업무 입력 형식을 확인해 주세요.")
    role = user.get("role")
    if role not in ("admin", "teacher") or (role == "teacher" and action not in _TEACHER_WRITES):
        raise PermissionError("이 업무를 처리할 권한이 없습니다.")
    try:
        if action in _FORMS:
            return _save(db, action, data, user)
        if action == "payment.adjust":
            pid = _integer(data.get("payment_id"))
            payment = _one(db, "payments", pid)
            amount = _integer(data.get("amount"))
            day = _sched.day(data.get("date"))
            reason = _field("reason", data.get("reason"))
            used = db.execute("SELECT COALESCE(SUM(amount),0) FROM payment_adjustments WHERE payment_id=?", (pid,)).fetchone()[0]
            if day < payment["date"] or amount > payment["amount"] - used:
                raise ValueError("원수납 날짜와 남은 정정 가능 금액을 확인해 주세요.")
            row = db.execute("INSERT INTO payment_adjustments(payment_id,amount,date,reason,actor_id) VALUES(?,?,?,?,?)",
                             (pid,amount,day,reason,user["id"]))
            return {"id":row.lastrowid}
        if action == "payment.add":
            return _pay(db, data)
        if action in ("attendance.save", "absence.report"):
            d = {**data, "enrollment_id":_integer(data.get("enrollment_id")),
                 "session_id":_integer(data.get("session_id"))}
            return _sched.attend(db,d,user) if action == "attendance.save" else _sched.report(db,d,user)
        if action in ("makeup.recommend", "makeup.confirm", "makeup.cancel"):
            d = {**data, "absence_id":_integer(data.get("absence_id"))}
            if action == "makeup.confirm":
                d["session_id"] = _integer(data.get("session_id"))
            return _sched.makeup(db,action,d,user)
    except sqlite3.IntegrityError as error:
        raise ValueError("연결할 항목이 없거나 같은 내역이 이미 등록되어 있습니다.") from error
    raise ValueError("지원하지 않는 업무입니다.")
