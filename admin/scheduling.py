"""Attendance and make-up scheduling inside the caller's SQLite transaction."""
import json
from datetime import date, datetime, time, timedelta, timezone

_KST = timezone(timedelta(hours=9))


def day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("날짜는 YYYY-MM-DD로 입력해 주세요.")


def hour(value):
    try:
        parsed = time.fromisoformat(value)
        if parsed.isoformat(timespec="minutes") == value and parsed.tzinfo is None:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("시간은 HH:MM으로 입력해 주세요.")


def _windows(raw):
    if not isinstance(raw, list) or len(raw) > 120:
        raise ValueError("가능 시간은 날짜와 시작·종료 시각의 목록이어야 합니다.")
    windows = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("가능 시간 형식을 확인해 주세요.")
        d, s, e = day(item.get("date")), hour(item.get("start")), hour(item.get("end"))
        if s >= e:
            raise ValueError("가능 시간의 종료는 시작보다 늦어야 합니다.")
        row = {"date": d, "start": s, "end": e}
        if row not in windows:
            windows.append(row)
    return windows


def _matches(windows, session):
    return any(w["date"] == session["date"] and w["start"] <= session["start"]
               and session["end"] <= w["end"] for w in windows)


def _note(db, aid, event, detail, user):
    db.execute("INSERT INTO history(absence_id,event,detail,actor_id) VALUES(?,?,?,?)",
               (aid, event, detail, user["id"]))


def _original(db, enrollment_id, session_id):
    return db.execute("""
        SELECT s.* FROM enrollments e JOIN sessions s ON s.class_id=e.class_id
        WHERE e.id=? AND s.id=? AND s.kind='regular' AND s.date>=e.start_date
          AND (e.end_date IS NULL OR s.date<=e.end_date)
    """, (enrollment_id, session_id)).fetchone()


def _attendance(db, eid, sid, status, user):
    old = db.execute("SELECT * FROM attendance WHERE enrollment_id=? AND session_id=?", (eid,sid)).fetchone()
    if old and old["status"] != status:
        db.execute("INSERT INTO record_revisions(record_type,record_id,previous,actor_id) VALUES(?,?,?,?)",
                   ("attendance",old["id"],json.dumps(dict(old),ensure_ascii=False),user["id"]))
    db.execute("""
        INSERT INTO attendance(enrollment_id,session_id,status) VALUES(?,?,?)
        ON CONFLICT(enrollment_id,session_id) DO UPDATE SET status=excluded.status
    """, (eid, sid, status))
    return db.execute("SELECT id FROM attendance WHERE enrollment_id=? AND session_id=?", (eid, sid)).fetchone()[0]


def report(db, d, user):
    eid, sid = d["enrollment_id"], d["session_id"]
    if not _original(db, eid, sid):
        raise ValueError("해당 학생의 원래 정규 회차를 선택해 주세요.")
    channel = d.get("channel")
    if not isinstance(channel, str) or not channel.strip() or len(channel) > 100:
        raise ValueError("접수 경로를 입력해 주세요.")
    channel = channel.strip()
    row = db.execute("SELECT * FROM absences WHERE enrollment_id=? AND session_id=?", (eid, sid)).fetchone()
    channels = json.loads(row["channels"]) if row else []
    old_windows = json.loads(row["availability"]) if row else []
    windows = _windows(d["availability"]) if "availability" in d else old_windows
    if not windows and old_windows and d.get("replace_availability") is not True:
        windows = old_windows
    if row and windows != old_windows:
        active = db.execute("""SELECT s.* FROM makeups m JOIN sessions s ON s.id=m.session_id
            WHERE m.absence_id=? AND m.status='confirmed'""", (row["id"],)).fetchone()
        if active and not _matches(windows, active):
            raise ValueError("확정된 보강을 취소한 뒤 가능 시간을 변경해 주세요.")
    added = channel not in channels
    if added:
        channels.append(channel)
    values = (json.dumps(channels, ensure_ascii=False), json.dumps(windows))
    if row:
        aid = row["id"]
        db.execute("UPDATE absences SET channels=?,availability=? WHERE id=?", (*values, aid))
    else:
        aid = db.execute("INSERT INTO absences(enrollment_id,session_id,channels,availability) VALUES(?,?,?,?)",
                         (eid, sid, *values)).lastrowid
    _attendance(db, eid, sid, "absent", user)
    if added or windows != old_windows:
        _note(db, aid, "reported" if not row else "updated", channel, user)
    return {"id": aid}


def attend(db, d, user):
    eid, sid, status = d["enrollment_id"], d["session_id"], d.get("status")
    if status not in ("present", "absent", "late"):
        raise ValueError("출결 상태를 선택해 주세요.")
    if _original(db, eid, sid):
        if status == "absent":
            report(db, {**d, "channel": d.get("channel", "출결")}, user)
        elif db.execute("SELECT 1 FROM absences WHERE enrollment_id=? AND session_id=?", (eid, sid)).fetchone():
            raise ValueError("접수된 원래 결석 기록은 보존합니다.")
    elif not db.execute("SELECT 1 FROM occupied WHERE enrollment_id=? AND session_id=? AND absence_id IS NOT NULL",
                        (eid, sid)).fetchone():
        raise ValueError("이 회차에 배정된 학생을 선택해 주세요.")
    return {"id": _attendance(db, eid, sid, status, user)}


def validate(db):
    if db.execute("""SELECT 1 FROM sessions a JOIN sessions b
        ON a.date=b.date AND a.id<b.id AND a.start<b.end AND b.start<a.end
        WHERE a.teacher_id=b.teacher_id OR a.room_id=b.room_id OR a.class_id=b.class_id LIMIT 1""").fetchone():
        raise ValueError("같은 시간에 반·교사·교실이 중복됩니다.")
    if db.execute("""SELECT 1 FROM occupied o JOIN sessions s ON s.id=o.session_id
        GROUP BY o.session_id HAVING COUNT(*)>s.capacity LIMIT 1""").fetchone():
        raise ValueError("해당 회차의 정원을 초과합니다.")
    if db.execute("""SELECT 1 FROM occupied GROUP BY student_id,session_id HAVING COUNT(*)>1 LIMIT 1""").fetchone():
        raise ValueError("학생이 같은 회차에 중복 배정됩니다.")
    if db.execute("""SELECT 1 FROM occupied a JOIN occupied b ON a.student_id=b.student_id AND a.session_id<b.session_id
        JOIN sessions x ON x.id=a.session_id JOIN sessions y ON y.id=b.session_id
        WHERE x.date=y.date AND x.start<y.end AND y.start<x.end LIMIT 1""").fetchone():
        raise ValueError("학생의 다른 수업과 시간이 겹칩니다.")


def _absence(db, aid):
    row = db.execute("""SELECT a.*,e.student_id,e.end_date,c.subject,c.level,s.date AS origin_date,s.end AS origin_end
        FROM absences a JOIN enrollments e ON a.enrollment_id=e.id JOIN classes c ON c.id=e.class_id
        JOIN sessions s ON s.id=a.session_id WHERE a.id=?""", (aid,)).fetchone()
    if not row:
        raise ValueError("결석 접수 내역을 선택해 주세요.")
    return row


def candidates(db, aid):
    a = _absence(db, aid)
    windows = json.loads(a["availability"])
    now = datetime.now(_KST)
    choices = db.execute("""
        SELECT s.*, s.capacity-(SELECT COUNT(*) FROM occupied o WHERE o.session_id=s.id
            AND (o.absence_id IS NULL OR o.absence_id<>?)) AS remaining
        FROM sessions s JOIN classes c ON c.id=s.class_id
        WHERE c.subject=? AND c.level=? AND s.id<>? AND (? IS NULL OR s.date<=?)
          AND (s.date,s.start)>=(?,?) AND (s.date,s.start)>(?,?)
          AND NOT EXISTS(SELECT 1 FROM occupied o JOIN sessions other ON other.id=o.session_id
              WHERE o.student_id=? AND (o.absence_id IS NULL OR o.absence_id<>?)
                AND other.date=s.date AND other.start<s.end AND s.start<other.end)
          AND NOT EXISTS(SELECT 1 FROM absences x JOIN enrollments e ON x.enrollment_id=e.id
              WHERE x.session_id=s.id AND e.student_id=?)
        ORDER BY CASE s.kind WHEN 'regular' THEN 0 ELSE 1 END,s.date,s.start,s.id
    """, (aid, a["subject"], a["level"], a["session_id"], a["end_date"], a["end_date"], a["origin_date"], a["origin_end"],
          now.date().isoformat(), now.strftime("%H:%M"), a["student_id"], aid, a["student_id"]))
    return [{"session_id": s["id"], "kind": s["kind"], "remaining": s["remaining"],
             "availability": "available" if windows else "check"} for s in choices
            if s["remaining"] > 0 and (not windows or _matches(windows, s))]


def makeup(db, action, d, user):
    aid = d["absence_id"]
    if action == "makeup.recommend":
        return {"candidates": candidates(db, aid)}
    a = _absence(db, aid)
    active = db.execute("SELECT * FROM makeups WHERE absence_id=? AND status='confirmed'", (aid,)).fetchone()
    # A second staff member may have assigned or moved this student since the dialog opened.
    previous = d.get("replaces")
    if (previous is not None and type(previous) is not int) or previous != (active["id"] if active else None):
        raise ValueError("배정 상태가 변경되었습니다. 새로 고침 후 다시 확인해 주세요.")
    if action == "makeup.confirm":
        sid = d["session_id"]
        if d.get("family_consent") is not True or d.get("staff_confirmed") is not True:
            raise ValueError("보호자 동의와 담당자 확인이 모두 필요합니다.")
        if not json.loads(a["availability"]):
            raise ValueError("보호자 가능 시간을 먼저 입력한 뒤 보강을 확정해 주세요.")
        if not any(c["session_id"] == sid for c in candidates(db, aid)):
            raise ValueError("현재 시간·정원·가능 시간 조건에 맞는 회차를 다시 선택해 주세요.")
        session = db.execute("""SELECT class_id,teacher_id,room_id,kind,date,start,end
                                FROM sessions WHERE id=?""", (sid,)).fetchone()
        if d.get("schedule") != dict(session):
            raise ValueError("검토한 수업 정보와 최신 일정이 다릅니다. 다시 확인해 주세요.")
        if active and active["session_id"] == sid:
            return {"id": active["id"]}
    elif not active:
        raise ValueError("취소할 보강이 없습니다.")
    if active:
        if db.execute("SELECT 1 FROM attendance WHERE enrollment_id=? AND session_id=?",
                      (a["enrollment_id"], active["session_id"])).fetchone():
            raise ValueError("출결을 기록한 보강은 변경할 수 없습니다.")
        db.execute("UPDATE makeups SET status='cancelled' WHERE id=?", (active["id"],))
        _note(db, aid, "cancelled", f"회차 {active['session_id']}", user)
    if action == "makeup.cancel":
        return {"id": active["id"]}
    mid = db.execute("""INSERT INTO makeups(absence_id,session_id,status,staff_id,family_consent,staff_confirmed)
        VALUES(?,?,'confirmed',?,1,1)""", (aid, sid, user["id"])).lastrowid
    _note(db, aid, "changed" if active else "confirmed", f"회차 {sid}", user)
    validate(db)
    return {"id": mid}
