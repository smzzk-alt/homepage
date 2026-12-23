"""Transactional upgrade from the original one-row-per-student/class office DB."""
from pathlib import Path
import sqlite3

VERSION = 1
FIELDS = "id,student_id,class_id,monthly_fee,start_date,end_date"


def execute_sql(db, script):
    # executescript() would commit the enclosing transaction before running DDL.
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("완성되지 않은 DB 설치 구문입니다.")


def version(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def install(db):
    """Run under the exclusive writer lock held by init_db, before committing."""
    if not db.in_transaction:
        raise RuntimeError("DB 초기화 트랜잭션이 필요합니다.")
    old_version = version(db)
    if old_version not in (0, VERSION):
        raise ValueError("지원하지 않는 DB 버전입니다. 프로그램 버전을 확인해 주세요.")
    cols = {row[1] for row in db.execute("PRAGMA table_info(enrollments)")}
    upgrade = old_version == 0 and bool(cols)
    if upgrade:
        # Refuse to discard any fields, triggers or application-specific indexes.
        unique_keys = [tuple(info[0] for info in db.execute(
            "SELECT name FROM pragma_index_info(?) ORDER BY seqno", (index[1],)
        )) for index in db.execute("PRAGMA index_list(enrollments)") if index[2]]
        if (not {"id","student_id","class_id","monthly_fee"} <= cols
                or cols - set(FIELDS.split(","))
                or unique_keys != [("student_id","class_id")]
                or db.execute("""SELECT 1 FROM sqlite_schema WHERE tbl_name='enrollments'
                    AND type IN ('index','trigger') AND sql IS NOT NULL""").fetchone()):
            raise ValueError("기존 수강 구조를 확인해 주세요. 자동 변환을 중단했습니다.")
        start = "start_date" if "start_date" in cols else "'0001-01-01' AS start_date"
        end = "end_date" if "end_date" in cols else "NULL AS end_date"
        db.execute(f"""CREATE TEMP TABLE previous_periods AS
            SELECT id,student_id,class_id,monthly_fee,{start},{end} FROM enrollments""")
        db.execute("DROP VIEW IF EXISTS occupied")
        db.execute("DROP TABLE enrollments")
    execute_sql(db, Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    if upgrade:
        db.execute(f"INSERT INTO enrollments({FIELDS}) SELECT {FIELDS} FROM previous_periods")
        if db.execute(f"SELECT {FIELDS} FROM previous_periods EXCEPT SELECT {FIELDS} FROM enrollments").fetchone():
            raise ValueError("수강 이력이 일치하지 않아 변환을 취소했습니다.")
        db.execute("DROP TABLE previous_periods")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("연결이 끊긴 업무 기록이 있어 DB 변환을 취소했습니다.")
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("DB 무결성 검사에 실패했습니다.")
    db.execute(f"PRAGMA user_version={VERSION}")
