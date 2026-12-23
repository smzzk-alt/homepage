CREATE TABLE IF NOT EXISTS students (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, grade TEXT NOT NULL, guardian_phone TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS teachers (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rooms (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS classes (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, subject TEXT NOT NULL, level TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollments (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students, class_id INTEGER NOT NULL REFERENCES classes,
 monthly_fee INTEGER NOT NULL CHECK(monthly_fee>=0), start_date TEXT NOT NULL, end_date TEXT,
 CHECK(end_date IS NULL OR start_date<=end_date)
);
CREATE INDEX IF NOT EXISTS enrollment_period ON enrollments(student_id,class_id,start_date,end_date);
-- Both end points are included. NULL is an open end, not a vacancy.
CREATE TRIGGER IF NOT EXISTS enrollment_insert_period BEFORE INSERT ON enrollments
WHEN EXISTS (
 SELECT 1 FROM enrollments e WHERE e.student_id=NEW.student_id AND e.class_id=NEW.class_id
 AND (NEW.end_date IS NULL OR e.start_date<=NEW.end_date)
 AND (e.end_date IS NULL OR NEW.start_date<=e.end_date)
)
BEGIN
 SELECT RAISE(ABORT,'overlapping_enrollment');
END;
CREATE TRIGGER IF NOT EXISTS enrollment_update_period
BEFORE UPDATE OF student_id,class_id,start_date,end_date ON enrollments
WHEN EXISTS (
 SELECT 1 FROM enrollments e WHERE e.student_id=NEW.student_id AND e.class_id=NEW.class_id
 AND e.id<>OLD.id AND (NEW.end_date IS NULL OR e.start_date<=NEW.end_date)
 AND (e.end_date IS NULL OR NEW.start_date<=e.end_date)
)
BEGIN
 SELECT RAISE(ABORT,'overlapping_enrollment');
END;
CREATE TABLE IF NOT EXISTS sessions (
 id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL REFERENCES classes, teacher_id INTEGER NOT NULL REFERENCES teachers,
 room_id INTEGER NOT NULL REFERENCES rooms, date TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL CHECK(start<end),
 capacity INTEGER NOT NULL CHECK(capacity>0), kind TEXT NOT NULL CHECK(kind IN ('regular','extra'))
);
CREATE INDEX IF NOT EXISTS sessions_date ON sessions(date,start,end);
CREATE TABLE IF NOT EXISTS books (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS units (id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS progress (
 id INTEGER PRIMARY KEY, enrollment_id INTEGER NOT NULL REFERENCES enrollments, unit_id INTEGER NOT NULL REFERENCES units,
 date TEXT NOT NULL, achievement TEXT NOT NULL, homework TEXT NOT NULL, next_plan TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
 id INTEGER PRIMARY KEY, enrollment_id INTEGER NOT NULL REFERENCES enrollments, month TEXT NOT NULL,
 amount INTEGER NOT NULL CHECK(amount>=0), UNIQUE(enrollment_id,month)
);
-- Billing is per student, class and calendar month, even for split periods.
CREATE TRIGGER IF NOT EXISTS invoice_insert_month BEFORE INSERT ON invoices
WHEN EXISTS (
 SELECT 1 FROM enrollments target
 JOIN enrollments period ON period.student_id=target.student_id AND period.class_id=target.class_id
 JOIN invoices i ON i.enrollment_id=period.id AND i.month=NEW.month
 WHERE target.id=NEW.enrollment_id
)
BEGIN
 SELECT RAISE(ABORT,'duplicate_class_month');
END;
CREATE TRIGGER IF NOT EXISTS invoice_update_month BEFORE UPDATE OF enrollment_id,month ON invoices
WHEN EXISTS (
 SELECT 1 FROM enrollments target
 JOIN enrollments period ON period.student_id=target.student_id AND period.class_id=target.class_id
 JOIN invoices i ON i.enrollment_id=period.id AND i.month=NEW.month
 WHERE target.id=NEW.enrollment_id AND i.id<>OLD.id
)
BEGIN
 SELECT RAISE(ABORT,'duplicate_class_month');
END;
CREATE TRIGGER IF NOT EXISTS invoice_keep_owner BEFORE UPDATE OF student_id,class_id ON enrollments
WHEN (NEW.student_id<>OLD.student_id OR NEW.class_id<>OLD.class_id)
 AND EXISTS (SELECT 1 FROM invoices WHERE enrollment_id=OLD.id)
BEGIN
 SELECT RAISE(ABORT,'invoiced_enrollment');
END;
CREATE TABLE IF NOT EXISTS payments (
 id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES invoices, amount INTEGER NOT NULL CHECK(amount>0),
 date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payment_adjustments (
 id INTEGER PRIMARY KEY, payment_id INTEGER NOT NULL REFERENCES payments, amount INTEGER NOT NULL CHECK(amount>0),
 date TEXT NOT NULL, reason TEXT NOT NULL, actor_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS record_revisions (
 id INTEGER PRIMARY KEY, record_type TEXT NOT NULL, record_id INTEGER NOT NULL, previous TEXT NOT NULL,
 actor_id INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS attendance (
 id INTEGER PRIMARY KEY, enrollment_id INTEGER NOT NULL REFERENCES enrollments, session_id INTEGER NOT NULL REFERENCES sessions,
 status TEXT NOT NULL CHECK(status IN ('present','late','absent')), UNIQUE(enrollment_id,session_id)
);
CREATE TABLE IF NOT EXISTS absences (
 id INTEGER PRIMARY KEY, enrollment_id INTEGER NOT NULL REFERENCES enrollments, session_id INTEGER NOT NULL REFERENCES sessions,
 channels TEXT NOT NULL DEFAULT '[]', availability TEXT NOT NULL DEFAULT '[]', UNIQUE(enrollment_id,session_id)
);
CREATE TABLE IF NOT EXISTS makeups (
 id INTEGER PRIMARY KEY, absence_id INTEGER NOT NULL REFERENCES absences, session_id INTEGER NOT NULL REFERENCES sessions,
 status TEXT NOT NULL CHECK(status IN ('confirmed','cancelled')), staff_id INTEGER NOT NULL,
 family_consent INTEGER NOT NULL CHECK(family_consent=1), staff_confirmed INTEGER NOT NULL CHECK(staff_confirmed=1)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_makeup ON makeups(absence_id) WHERE status='confirmed';
CREATE INDEX IF NOT EXISTS makeup_seats ON makeups(session_id,status);
CREATE TABLE IF NOT EXISTS history (
 id INTEGER PRIMARY KEY, absence_id INTEGER NOT NULL REFERENCES absences,
 event TEXT NOT NULL, detail TEXT NOT NULL, actor_id INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
DROP VIEW IF EXISTS occupied;
CREATE VIEW occupied AS
 SELECT s.id AS session_id,e.student_id AS student_id,e.id AS enrollment_id,NULL AS absence_id
 FROM sessions s JOIN enrollments e ON e.class_id=s.class_id
 WHERE s.kind='regular' AND s.date>=e.start_date AND (e.end_date IS NULL OR s.date<=e.end_date)
 AND NOT EXISTS (SELECT 1 FROM absences a WHERE a.enrollment_id=e.id AND a.session_id=s.id)
 UNION ALL
 SELECT m.session_id,e.student_id,e.id,a.id FROM makeups m JOIN absences a ON a.id=m.absence_id
 JOIN enrollments e ON e.id=a.enrollment_id WHERE m.status='confirmed';
