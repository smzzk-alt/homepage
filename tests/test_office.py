"""Office acceptance checks. Run with python -m unittest discover -s tests -p 'test_office.py'."""
import concurrent.futures
from datetime import date, timedelta
from pathlib import Path
import secrets
import sqlite3
import tempfile
import threading
import unittest

from fastapi.testclient import TestClient
from admin.server import create_app, create_user, database, init_db


class OfficeTests(unittest.TestCase):
    origin = "http://testserver"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "fictional.sqlite"
        init_db(self.path, demo=True)
        self.password = secrets.token_urlsafe(24)
        create_user(self.path, "qa_admin", self.password, "가상 관리자", "admin")
        create_user(self.path, "qa_teacher", self.password, "가상 교사", "teacher")
        self.admin = self.client("qa_admin")
        self.teacher = self.client("qa_teacher")
        self.today = (date.today() + timedelta(days=10)).isoformat()
        self.tomorrow = (date.today() + timedelta(days=11)).isoformat()

    def client(self, username=None):
        client = TestClient(create_app(self.path))
        self.addCleanup(client.close)
        client.headers.update({"Origin": self.origin})
        if username:
            response = client.post("/api/login", json={"username": username, "password": self.password})
            self.assertEqual(response.status_code, 200, response.text)
            client.headers["X-CSRF-Token"] = response.json()["csrf"]
        return client

    def action(self, name, data, client=None):
        return (client or self.admin).post("/api/action", json={"action": name, "data": data})

    def success(self, action, **data):
        response = self.action(action, data)
        self.assertTrue(response.is_success, response.text)
        return response.json()

    def make(self, action, **data):
        return self.success(action, **data)["id"]

    def state(self, client=None):
        response = (client or self.admin).get("/api/state")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def roster(self):
        self.teacher_id = self.make("teacher.save", name="가상 교사")
        self.room = self.make("room.save", name="가상 교실")
        self.course = self.make("class.save", name="가상 테스트반", subject="수학", level="초등")
        self.regular = self.session("regular", self.today, 4)

    def session(self, kind, day, capacity):
        return self.make("session.save", class_id=self.course, teacher_id=self.teacher_id,
                         room_id=self.room, date=day, start="15:00", end="15:50",
                         capacity=capacity, kind=kind)

    def enroll(self, name):
        student = self.make("student.save", name=name, grade="초4", guardian_phone="010-0000-0000")
        return self.make("enrollment.save", student_id=student, class_id=self.course, monthly_fee=90000)

    def absence(self, enrollment, channel):
        return self.make("absence.report", enrollment_id=enrollment, session_id=self.regular,
                         channel=channel, availability=[{"date":self.tomorrow,"start":"14:45","end":"16:00"}])

    def schedule(self, session):
        row = next(s for s in self.state()["sessions"] if s["id"]==session)
        return {key:row[key] for key in ("class_id","teacher_id","room_id","kind","date","start","end")}

    def test_permissions_and_announcements(self):
        guest = self.client()
        self.assertEqual(guest.get("/api/session").status_code, 401)
        self.assertEqual(guest.get("/api/state").status_code, 401)
        self.assertEqual(self.action("student.save", {"name":"가상"}, guest).status_code, 401)
        self.assertFalse(self.action("notice.save", dict(kind="holiday",date=self.today),self.teacher).is_success)
        self.assertFalse(self.action("notice.save", dict(kind="holiday",date=self.today,note="가상 비공개")).is_success)
        self.assertFalse(self.action("student.save", {"name":"가상"}, self.teacher).is_success)
        self.roster()
        enrollment = self.enroll("가상 비공개")
        self.make("invoice.save", enrollment_id=enrollment, month=self.today[:7], amount=90000)
        teacher = self.state(self.teacher)
        for key in ("invoices","payments","payment_adjustments"):
            self.assertNotIn(key, teacher)
        self.assertTrue(all("monthly_fee" not in row for row in teacher["enrollments"]))
        self.assertNotIn("010-0000-0000", str(teacher))
        event = self.make("notice.save", kind="math", date=self.today, start="13:00", end="13:50")
        route = "/api/public/notices"
        def rows():
            response = guest.get(route)
            self.assertTrue(response.is_success)
            data = response.json()
            self.assertEqual(set(data), {"demo","notices"})
            for notice in data["notices"]:
                self.assertEqual(set(notice), {"kind","date","start","end"})
            return data["notices"]
        notice = dict(kind="math", date=self.today, start="13:00", end="13:50")
        self.assertNotIn(notice, rows())
        stale = dict(notice, start="12:00")
        self.assertFalse(self.action("notice.approve", {"id":event,"reviewed":True,"schedule":stale}).is_success)
        self.assertNotIn(notice, rows())
        self.success("notice.approve", id=event, reviewed=True, schedule=notice)
        self.assertIn(notice, rows())
        self.success("notice.withdraw", id=event)
        self.assertNotIn(notice, rows())
        self.admin.headers.pop("X-CSRF-Token")
        self.assertFalse(self.action("notice.approve", {"id":event, "reviewed":True}).is_success)

    def test_learning_billing_attendance_persist(self):
        self.roster()
        enrollment = self.enroll("가상 기록")
        book = self.make("book.save", title="가상 교재")
        unit = self.make("unit.save", book_id=book, title="가상 단원")
        progress = self.make("progress.save", enrollment_id=enrollment, unit_id=unit, date=self.today,
                             achievement="가상 학습 달성", homework="가상 과제", next_plan="가상 다음 진도")
        attendance = self.make("attendance.save", enrollment_id=enrollment, session_id=self.regular, status="late")
        invoice = self.make("invoice.save", enrollment_id=enrollment, month=self.today[:7], amount=90000)
        def bill(state):
            return next(i for i in state["invoices"] if i["id"] == invoice)
        self.assertEqual(bill(self.state())["balance"], 90000)
        first_payment = self.make("payment.add", invoice_id=invoice, amount=30000, date=self.today)
        current = bill(self.state())
        self.assertEqual((current["balance"], current["status"]), (60000, "partial"))
        self.make("payment.add", invoice_id=invoice, amount=60000, date=self.today)
        reopened = self.state(self.client("qa_admin"))
        self.assertEqual((bill(reopened)["balance"],bill(reopened)["status"]), (0,"paid"))
        self.make("payment.adjust", payment_id=first_payment, amount=5000, date=self.today, reason="가상 수납 정정")
        revised = self.state()
        self.assertEqual((bill(revised)["balance"], bill(revised)["status"]), (5000, "partial"))
        self.assertTrue(any(p["id"] == first_payment and p["amount"] == 30000 for p in revised["payments"]))
        self.assertTrue(any(p["payment_id"] == first_payment and p["amount"] == 5000
                            for p in revised["payment_adjustments"]))
        self.assertTrue(any(x["id"] == progress for x in reopened["progress"]))
        self.assertTrue(any(x["id"] == attendance and x["status"] == "late" for x in reopened["attendance"]))

    def test_repeated_payment_request_and_enrollment_end_date(self):
        self.roster()
        enrollment = self.enroll("가상 종료")
        invoice = self.make("invoice.save", enrollment_id=enrollment, month=self.today[:7], amount=90000)
        payment = {"action":"payment.add", "data":{"invoice_id":invoice, "amount":10000, "date":self.today}}
        headers = {"Idempotency-Key":secrets.token_urlsafe(15)}
        responses = [self.admin.post("/api/action", json=payment, headers=headers) for _ in range(2)]
        self.assertTrue(all(r.is_success for r in responses))
        self.assertEqual(responses[0].json(), responses[1].json())
        self.assertEqual(sum(p["amount"] for p in self.state()["payments"] if p["invoice_id"] == invoice),10000)
        self.make("enrollment.save", id=enrollment, end_date=self.today)
        ended_session = self.session("regular", self.tomorrow, 2)
        self.assertFalse(self.action("attendance.save", dict(enrollment_id=enrollment,
                                                             session_id=ended_session, status="present")).is_success)
        self.assertTrue(any(p["invoice_id"] == invoice for p in self.state()["payments"]))

    def test_start_date_respects_historical_capacity(self):
        self.roster()
        self.make("session.save",id=self.regular,capacity=1)
        self.enroll("가상 기존")
        other = self.make("student.save",name="가상 신규",grade="초4")
        joined = self.make("enrollment.save",student_id=other,class_id=self.course,start_date=self.tomorrow)
        self.assertFalse(self.action("attendance.save",dict(enrollment_id=joined,session_id=self.regular,
                                                           status="present")).is_success)
        self.assertFalse(self.action("enrollment.save",dict(id=joined,start_date=self.today)).is_success)
        new = self.session("regular", self.tomorrow, 2)
        self.make("attendance.save",enrollment_id=joined,session_id=new,status="present")
        later = (date.fromisoformat(self.tomorrow)+timedelta(days=1)).isoformat()
        self.assertFalse(self.action("enrollment.save",dict(id=joined,start_date=later)).is_success)

    def test_room_teacher_and_student_schedule_conflicts(self):
        self.roster()
        enrollment = self.enroll("가상 일정")
        student = next(row["student_id"] for row in self.state()["enrollments"] if row["id"] == enrollment)
        other_teacher = self.make("teacher.save", name="가상 보조교사")
        other_room = self.make("room.save", name="가상 교실 이")
        other_course = self.make("class.save", name="가상 다른 반", subject="독서", level="초등")
        slot = dict(class_id=other_course, teacher_id=other_teacher, room_id=other_room,
                    date=self.today, start="15:30", end="16:20", capacity=1, kind="regular")
        for field, shared_id in [("teacher_id", self.teacher_id), ("room_id", self.room)]:
            self.assertFalse(self.action("session.save", {**slot, field:shared_id}).is_success)
        self.make("session.save", **slot)
        self.assertFalse(self.action("enrollment.save", {"student_id":student, "class_id":other_course,
                                                         "monthly_fee":90000}).is_success)
        self.assertFalse(any(row["class_id"] == other_course and row["student_id"] == student
                             for row in self.state()["enrollments"]))

    def test_makeup_preference_stale_changes_and_origin(self):
        self.roster()
        enrollment = self.enroll("가상 배정")
        extra = self.session("extra", self.tomorrow, 1)
        alternate = self.make("class.save", name="가상 대체반", subject="수학", level="초등")
        regular = self.make("session.save", class_id=alternate, teacher_id=self.teacher_id,
                            room_id=self.room, date=self.tomorrow, start="16:00", end="16:50",
                            capacity=1, kind="regular")
        aid = self.make("absence.report", enrollment_id=enrollment, session_id=self.regular,
                        channel="문자", availability=[{"date":self.tomorrow,"start":"14:00","end":"17:00"}])
        choices = self.success("makeup.recommend", absence_id=aid)["candidates"]
        self.assertEqual([r["session_id"] for r in choices], [regular, extra])
        self.assertFalse(self.state()["makeups"])
        data = dict(absence_id=aid, family_consent=True, staff_confirmed=True)
        checked = self.schedule(regular)
        self.make("session.save", id=regular, start="16:05")
        self.assertFalse(self.action("makeup.confirm",dict(data,session_id=regular,schedule=checked)).is_success)
        first = self.make("makeup.confirm", session_id=regular, schedule=self.schedule(regular), **data)
        self.assertFalse(self.action("makeup.confirm", dict(data,session_id=extra,schedule=self.schedule(extra))).is_success)
        second = self.make("makeup.confirm", replaces=first, session_id=extra, schedule=self.schedule(extra), **data)
        self.assertFalse(self.action("makeup.cancel", dict(absence_id=aid,replaces=first)).is_success)
        self.success("attendance.save", enrollment_id=enrollment, session_id=extra, status="present")
        saved = self.state()
        self.assertEqual([r["id"] for r in saved["makeups"] if r["status"]=="confirmed"],[second])
        self.assertEqual({r["session_id"]:r["status"] for r in saved["attendance"]},
                         {self.regular:"absent",extra:"present"})
        self.assertIn("changed",[r["event"] for r in saved["history"]])

    def test_makeup_capacity_consent_and_history(self):
        self.roster()
        first, second = (self.enroll(name) for name in ("가상 경쟁 일", "가상 경쟁 이"))
        extra = self.session("extra", self.tomorrow, 1)
        absences = [self.absence(e, "phone") for e in (first,second)]
        self.assertEqual(self.absence(first, "가상 메신저"), absences[0])
        merged = [row for row in self.state()["absences"] if row["id"] == absences[0]]
        self.assertEqual(len(merged), 1)
        self.assertCountEqual(merged[0]["channels"], ["phone", "가상 메신저"])
        self.success("absence.report", enrollment_id=first, session_id=self.regular, channel="phone",
                     availability=[], replace_availability=True)
        unchecked = self.success("makeup.recommend", absence_id=absences[0])["candidates"]
        self.assertTrue(any(x["session_id"] == extra and x["availability"] == "check" for x in unchecked))
        schedule = self.schedule(extra)
        self.assertFalse(self.action("makeup.confirm", dict(absence_id=absences[0], session_id=extra,schedule=schedule,
                                                            staff_confirmed=True, family_consent=True)).is_success)
        self.absence(first, "phone")
        candidates = self.success("makeup.recommend", absence_id=absences[0])["candidates"]
        self.assertTrue(any(x["session_id"] == extra and x["availability"] == "available" for x in candidates))
        def confirm_data(absence):
            return dict(absence_id=absence,session_id=extra,schedule=schedule,family_consent=True,staff_confirmed=True)
        for field in ("family_consent", "staff_confirmed"):
            data = confirm_data(absences[0])
            data[field] = False
            self.assertFalse(self.action("makeup.confirm",data).is_success)
        clients = [self.client("qa_admin") for _ in absences]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            pending = [ex.submit(self.action, "makeup.confirm", confirm_data(a), c) for a,c in zip(absences,clients)]
            results = [p.result() for p in pending]
        self.assertEqual(sum(r.is_success for r in results),1, [r.text for r in results])
        winner = absences[next(i for i,r in enumerate(results) if r.is_success)]
        after = self.state()
        self.assertEqual(sum(x["session_id"]==extra and x["status"]=="confirmed" for x in after["makeups"]),1)
        active = next(x for x in after["makeups"] if x["absence_id"]==winner and x["status"]=="confirmed")
        self.success("makeup.cancel",absence_id=winner, replaces=active["id"])
        after = self.state(self.client("qa_admin"))
        self.assertTrue(any(x["absence_id"]==winner and x["status"]=="cancelled" for x in after["makeups"]))
        self.assertGreaterEqual(sum(x["absence_id"]==winner for x in after["history"]),2)

    def test_march_pause_may_preserves_history_and_capacity(self):
        self.roster()
        student = self.make("student.save", name="가상 복귀", grade="초4")
        course = self.make("class.save", name="가상 복귀반", subject="수학", level="초등")
        periods = dict(student_id=student, class_id=course)
        sessions = [self.make("session.save", class_id=course, teacher_id=self.teacher_id,
                              room_id=self.room, date=f"2026-{m:02d}-12", start="09:00", end="09:50",
                              capacity=1, kind="regular") for m in (3,4,5)]
        march = self.make("enrollment.save", **periods, start_date="2026-03-01",
                          end_date="2026-03-31", monthly_fee=91000)
        invoice = self.make("invoice.save", enrollment_id=march, month="2026-03")
        self.make("payment.add",invoice_id=invoice,date="2026-03-01",amount=91000)
        self.make("attendance.save",enrollment_id=march,session_id=sessions[0],status="present")
        book = self.make("book.save",title="가상 교재")
        unit = self.make("unit.save",book_id=book,title="가상 단원")
        self.make("progress.save",enrollment_id=march,unit_id=unit,date="2026-03-12",achievement="가상 기록")
        before = self.state()
        may = self.make("enrollment.save", **periods, start_date="2026-05-01", monthly_fee=92000)
        self.assertNotEqual(march, may)
        with database(self.path) as db:
            seats = [tuple(r) for r in db.execute("SELECT session_id,enrollment_id FROM occupied ORDER BY session_id")]
        self.assertEqual(seats, [(sessions[0],march),(sessions[2],may)])
        for eid in (march,may):
            for action, fields in [
                ("invoice.save",dict(month="2026-04")),
                ("attendance.save",dict(session_id=sessions[1],status="present")),
                ("absence.report",dict(session_id=sessions[1],channel="문자")),
                ("progress.save",dict(date="2026-04-12",unit_id=unit)),
            ]:
                self.assertEqual(self.action(action,dict(enrollment_id=eid,**fields)).status_code,400)
        self.assertEqual(self.action("invoice.save",dict(enrollment_id=march,month="2026-05")).status_code,400)
        self.assertEqual(self.action("attendance.save",dict(enrollment_id=may,session_id=sessions[0],status="late")).status_code,400)
        # During the pause the single April seat can actually be assigned to another pupil.
        guest = self.make("student.save",name="가상 4월",grade="초4")
        self.make("enrollment.save",student_id=guest,class_id=course,start_date="2026-04-01",end_date="2026-04-30")
        self.make("invoice.save",enrollment_id=may,month="2026-05")
        self.make("attendance.save",enrollment_id=may,session_id=sessions[2],status="late")
        after = self.state(self.client("qa_admin"))
        for table in ("enrollments","invoices","payments","attendance","progress"):
            self.assertEqual(after[table][:len(before[table])],before[table])
        self.assertEqual([(i["month"],i["balance"],i["enrollment_id"]) for i in after["invoices"]],
                         [("2026-03",0,march),("2026-05",92000,may)])
        self.assertEqual([(a["enrollment_id"],a["status"]) for a in after["attendance"]],
                         [(march,"present"),(may,"late")])

    def test_inclusive_overlap_and_monthly_invoice_edits(self):
        self.roster()
        student = self.make("student.save", name="가상 기간", grade="초4")
        key = dict(student_id=student,class_id=self.course)
        first = self.make("enrollment.save",**key,start_date="2026-03-01",end_date="2026-03-15")
        for start,end in [("2026-02-28",None),("2026-03-15","2026-03-16"),
                          ("2026-03-05","2026-03-10"),("2026-02-20","2026-03-01")]:
            blocked = self.action("enrollment.save",dict(**key,start_date=start,end_date=end))
            self.assertIn("겹칩니다",blocked.json()["detail"])
        second = self.make("enrollment.save",**key,start_date="2026-03-16")
        for change in [dict(id=first,end_date=None),dict(id=first,end_date="2026-03-16"),
                       dict(id=second,start_date="2026-03-15"),dict(**key,start_date="2027-01-01")]:
            self.assertEqual(self.action("enrollment.save",change).status_code,400)
        one = self.make("invoice.save",enrollment_id=first,month="2026-03",amount=50000)
        two = self.make("invoice.save",enrollment_id=second,month="2026-04",amount=60000)
        for change in [dict(enrollment_id=second,month="2026-03"),dict(id=two,month="2026-03")]:
            self.assertIn("이미 있습니다",self.action("invoice.save",change).json()["detail"])
        self.make("invoice.save",id=one,amount=55000)
        alternate = self.make("class.save",name="가상 타 과목",subject="독서",level="초등")
        other = self.make("enrollment.save",student_id=student,class_id=alternate,start_date="2026-03-16")
        self.make("invoice.save",enrollment_id=other,month="2026-03",amount=30000)
        self.assertEqual([(b["month"],b["amount"]) for b in self.state()["invoices"]],
                         [("2026-03",55000),("2026-04",60000),("2026-03",30000)])

    def race(self, operations):
        clients = [self.client("qa_admin") for _ in operations]
        gate = threading.Barrier(len(clients))
        def submit(client, action, data):
            gate.wait(timeout=10)
            return self.action(action,data,client)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(clients)) as pool:
            futures = [pool.submit(submit,c,*op) for c,op in zip(clients,operations)]
            results = [f.result(timeout=20) for f in futures]
        self.assertEqual(sorted(r.status_code for r in results),[200,400],[r.text for r in results])

    def test_simultaneous_period_and_split_month_billing(self):
        self.roster()
        student = self.make("student.save",name="가상 동시",grade="초4")
        values = dict(student_id=student,class_id=self.course,start_date="2026-03-01",end_date="2026-03-15")
        self.race([("enrollment.save",values)]*2)
        first, = self.state()["enrollments"]
        second = self.make("enrollment.save",student_id=student,class_id=self.course,start_date="2026-03-16")
        self.race([("invoice.save",dict(enrollment_id=e,month="2026-03",amount=90000))
                   for e in (first["id"],second)])
        self.assertEqual(len(self.state()["invoices"]),1)

    def test_reentry_competes_with_makeup_for_last_regular_seat(self):
        self.roster()
        eid = self.enroll("가상 보강")
        aid = self.absence(eid, "문자")
        returning = self.make("student.save",name="가상 재등록",grade="초4")
        other = self.make("class.save",name="가상 복귀반",subject="수학",level="초등")
        previous = (date.fromisoformat(self.today)-timedelta(days=1)).isoformat()
        self.make("enrollment.save",student_id=returning,class_id=other,start_date=previous,end_date=previous)
        slot = self.make("session.save",class_id=other,teacher_id=self.teacher_id,room_id=self.room,
                         date=self.tomorrow,start="15:00",end="15:50",kind="regular",capacity=1)
        self.assertEqual(self.success("makeup.recommend",absence_id=aid)["candidates"][0]["remaining"],1)
        self.race([
            ("makeup.confirm",dict(absence_id=aid,session_id=slot,schedule=self.schedule(slot),
                                   family_consent=True,staff_confirmed=True)),
            ("enrollment.save",dict(student_id=returning,class_id=other,start_date=self.tomorrow)),
        ])
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM occupied WHERE session_id=?",(slot,)).fetchone()[0],1)
        state = self.state()
        self.assertEqual(len(state["makeups"])+len(state["enrollments"]),3)
        self.assertEqual(state["attendance"][0]["status"],"absent")


class MigrationTests(unittest.TestCase):
    def legacy(self, *, orphan=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)/"fictional.sqlite"
        # Minimal version-zero fixture with pre-existing child identifiers.
        with database(path,write=True) as db:
            db.executescript("""
                PRAGMA foreign_keys=OFF;
                CREATE TABLE office_config(demo INTEGER NOT NULL);
                INSERT INTO office_config VALUES(1);
                CREATE TABLE students(id INTEGER PRIMARY KEY,name TEXT,grade TEXT,guardian_phone TEXT);
                INSERT INTO students VALUES(21,'가상 복귀','초4','');
                CREATE TABLE classes(id INTEGER PRIMARY KEY,name TEXT,subject TEXT,level TEXT);
                INSERT INTO classes VALUES(22,'가상반','수학','초등');
                CREATE TABLE enrollments(id INTEGER PRIMARY KEY,student_id INTEGER REFERENCES students,
                    class_id INTEGER REFERENCES classes,monthly_fee INTEGER,start_date TEXT,end_date TEXT,
                    UNIQUE(student_id,class_id));
                INSERT INTO enrollments VALUES(41,21,22,91000,'2026-03-01','2026-03-31');
                CREATE TABLE invoices(id INTEGER PRIMARY KEY,enrollment_id INTEGER REFERENCES enrollments,
                    month TEXT,amount INTEGER,UNIQUE(enrollment_id,month));
                CREATE TABLE payments(id INTEGER PRIMARY KEY,invoice_id INTEGER REFERENCES invoices,
                    amount INTEGER,date TEXT);
            """)
            db.execute("INSERT INTO invoices VALUES(53,?,'2026-03',91000)",(999 if orphan else 41,))
            db.execute("INSERT INTO payments VALUES(67,53,91000,'2026-03-05')")
        return path

    def test_upgrade_is_repeatable_and_preserves_keys(self):
        path = self.legacy()
        with self.assertRaisesRegex(ValueError,"DB 버전"):
            create_app(path)
        for _ in range(2):
            init_db(path,demo=True)
            with database(path) as db:
                self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0],1)
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                self.assertEqual(tuple(db.execute("SELECT * FROM enrollments").fetchone()),
                                 (41,21,22,91000,"2026-03-01","2026-03-31"))
                self.assertEqual(tuple(db.execute("SELECT * FROM invoices").fetchone()),(53,41,"2026-03",91000))
                self.assertEqual(tuple(db.execute("SELECT * FROM payments").fetchone()),(67,53,91000,"2026-03-05"))
        with database(path,write=True) as db:
            db.execute("INSERT INTO enrollments VALUES(42,21,22,92000,'2026-05-01',NULL)")
            with self.assertRaisesRegex(sqlite3.IntegrityError,"overlapping_enrollment"):
                db.execute("UPDATE enrollments SET end_date='2026-05-01' WHERE id=41")

    def test_failed_upgrade_restores_old_schema_and_data(self):
        path = self.legacy(orphan=True)
        def dump():
            with database(path) as db:
                return tuple(db.iterdump())
        before = dump()
        with self.assertRaisesRegex(ValueError,"연결이 끊긴"):
            init_db(path,demo=True)
        self.assertEqual(dump(),before)
        with database(path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],0)
