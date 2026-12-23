"""Run locally with PYTHONPATH=. python tests/office_browser.py --screenshots /path/to/output."""
import argparse
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import tempfile
import threading
import time

from playwright.sync_api import expect, sync_playwright
import uvicorn
from admin.server import create_app, create_user, database, init_db, run_action


def seed_demo(db):
    """Initialize a fresh, explicitly marked fictional dataset for visual checks."""
    init_db(db, demo=True)
    password = secrets.token_urlsafe(24)
    actor_id = create_user(db, "qa_browser", password, "가상 관리자", "admin")
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    with database(db, write=True) as connection:
        def add(action, **values):
            return run_action(connection, {"id":actor_id,"role":"admin"},
                              {"action":action,"data":values}, None)["id"]

        teacher = add("teacher.save", name="가상 교사")
        room = add("room.save", name="가상 1교실")
        for index, (subject, start, end) in enumerate([("수학","14:00","14:50"),("독서","16:00","16:50")]):
            course = add("class.save", name=f"가상 {subject}반", subject=subject, level="초등")
            session = add("session.save", class_id=course, teacher_id=teacher, room_id=room,
                          date=today.isoformat(), start=start, end=end, capacity=8, kind="regular")
            for student_index, label in enumerate(["하나","두리"]):
                student = add("student.save", name=f"가상 {subject}{label}", grade="초4")
                enrollment = add("enrollment.save", student_id=student, class_id=course, monthly_fee=90000)
                invoice = add("invoice.save", enrollment_id=enrollment, month=today.strftime("%Y-%m"), amount=90000)
                if student_index == 1:
                    add("payment.add", invoice_id=invoice, amount=90000, date=today.isoformat())
                elif index == 0:
                    add("absence.report", enrollment_id=enrollment, session_id=session, channel="가상 전화", availability=[])
        alternate = add("class.save", name="가상 대체반", subject="수학", level="초등")
        for kind, start, end in [("extra","15:00","15:50"),("regular","17:00","17:50")]:
            add("session.save", class_id=alternate, teacher_id=teacher, room_id=room,
                date=(today + timedelta(days=1)).isoformat(), start=start, end=end, capacity=1, kind=kind)
        for offset, kind, start, end in [(1,"math","14:00","14:50"), (3,"reading","16:00","16:50")]:
            schedule = dict(kind=kind, date=(today + timedelta(days=offset)).isoformat(), start=start, end=end)
            notice = add("notice.save", **schedule)
            add("notice.approve", id=notice, reviewed=True, schedule=schedule)
    return password


@contextmanager
def fictional_office(db):
    password = seed_demo(db)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(db), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("개발 서버 시작 실패")
                time.sleep(0.05)
            else:
                raise RuntimeError("개발 서버 대기 시간 초과")
            yield f"http://127.0.0.1:{port}", password
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def check_student_workflow(page, name):
    """Exercise the same student's full workflow exclusively through staff controls."""
    dialog = page.get_by_role("dialog")
    main = page.locator("#main")
    def nav(label):
        page.locator("#navigation").get_by_role("button",name=label,exact=True).click()
    def begin(label):
        main.get_by_role("button",name=label+" 추가",exact=True).click()
        expect(dialog).to_be_visible()
    def fill(field, value):
        dialog.locator(f'[name="{field}"]').fill(value)
    def choose(field, contains):
        select = dialog.locator(f'select[name="{field}"]')
        option = select.locator("option").filter(has_text=contains)
        expect(option).to_have_count(1)
        select.select_option(value=option.get_attribute("value"))
    def save(label="저장"):
        with page.expect_response(lambda r: r.url.endswith("/api/state"), timeout=5000):
            dialog.get_by_role("button",name=label,exact=True).click()
        expect(dialog).not_to_be_visible()
    nav("학생·수강")
    begin("수강 등록")
    choose("student_id",name)
    choose("class_id","가상 수학반")
    fill("monthly_fee","95000")
    save()
    expect(main).to_contain_text("95,000원")
    nav("교재·학습")
    begin("교재")
    fill("title","가상 교재")
    save()
    expect(main).to_contain_text("가상 교재")
    begin("단원")
    choose("book_id","가상 교재")
    fill("title","가상 분수")
    save()
    begin("학습 기록")
    choose("enrollment_id", name)
    choose("unit_id", "가상 분수")
    fill("achievement","가상 개념 이해")
    fill("homework","가상 연습 문제")
    fill("next_plan","가상 소수")
    save()
    expect(main).to_contain_text("가상 소수")
    nav("수강료")
    begin("월별 청구")
    choose("enrollment_id",name)
    expect(dialog.locator('[name="amount"]')).to_have_value("95000")
    save()
    invoice = main.locator("tr").filter(has_text=name).filter(has_text="95,000원")
    invoice.get_by_role("button",name="수납 등록").click()
    fill("amount","40000")
    save()
    expect(invoice).to_contain_text("55,000원")
    nav("출결·보강")
    next_day = (datetime.now(ZoneInfo("Asia/Seoul")).date() + timedelta(days=1)).isoformat()
    for channel in ("문자","전화"):
        begin("결석 접수")
        choose("session_id","14:00 / 가상 수학반")
        choose("enrollment_id",name)
        fill("channel",channel)
        if channel == "문자":
            dialog.get_by_role("button",name="가능 시간 추가").click()
            for key,value in [("date",next_day),("start","14:00"),("end","18:00")]:
                dialog.locator(f'[data-slot="{key}"]').fill(value)
        save()
    absence = main.locator("tr").filter(has_text=name).filter(has_text="보강 후보")
    expect(absence).to_have_count(1)
    expect(absence).to_contain_text("문자, 전화")
    absence.get_by_role("button",name="보강 후보").click()
    choices = dialog.locator("tbody tr")
    expect(choices).to_have_count(2)
    expect(choices.first).to_contain_text("정규")
    expect(choices.last).to_contain_text("별도 보강")
    choices.first.get_by_role("button",name="선택").click()
    dialog.get_by_label("가족의 해당 일정 동의를 확인했습니다").check()
    dialog.get_by_label("담당자가 배정을 확인했습니다").check()
    save("보강 확정")
    expect(absence).to_contain_text("확정")
    page.reload()
    nav("출결·보강")
    expect(absence).to_contain_text("확정")
    expect(main.locator("tr").filter(has_text=name).filter(has_text="결석").filter(has_text="수정")).to_have_count(1)


def check_reentry(page):
    """Create a break and return from the actual staff menus without editing history."""
    main = page.locator("#main")
    dialog = page.get_by_role("dialog")
    name, course = "가상 복귀학생", "가상 복귀반"

    def nav(label):
        page.locator("#navigation").get_by_role("button",name=label,exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label

    def begin(label):
        main.get_by_role("button",name=label+" 추가",exact=True).click()
        expect(dialog).to_be_visible()

    def field(key):
        return dialog.locator(f'[name="{key}"]')

    def options(key, text):
        return field(key).locator("option").filter(has_text=text)

    def choose(key, text):
        option = options(key,text)
        expect(option).to_have_count(1)
        field(key).select_option(value=option.get_attribute("value"))

    def save():
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), dialog.inner_text()[:100]
        with page.expect_response(lambda r: r.url.endswith("/api/action")) as result:
            dialog.get_by_role("button",name="저장",exact=True).click()
        assert result.value.ok, result.value.text()
        expect(dialog).not_to_be_visible()

    def bill(month, amount):
        nav("수강료")
        begin("월별 청구")
        field("month").fill(month)
        choose("enrollment_id",name)
        expect(options("enrollment_id",name)).to_contain_text(month+"-01")
        expect(field("amount")).to_have_value(amount)
        save()

    def attendance(month):
        nav("출결·보강")
        begin("출결")
        choose("session_id",month+"-12 09:00 / "+course)
        if month == "2026-04":
            expect(options("enrollment_id",name)).to_have_count(0)
            dialog.get_by_role("button",name="닫기").click()
        else:
            choose("enrollment_id",name)
            expect(options("enrollment_id",name)).to_contain_text(month+"-01")
            field("status").select_option("present")
            save()

    nav("학생·수강")
    begin("학생")
    field("name").fill(name)
    field("grade").fill("초4")
    save()
    begin("수업")
    field("name").fill(course)
    field("subject").fill("수학")
    field("level").fill("초등")
    save()
    begin("수강 등록")
    choose("student_id",name)
    choose("class_id",course)
    field("monthly_fee").fill("91000")
    field("start_date").fill("2026-03-01")
    field("end_date").fill("2026-03-31")
    save()
    nav("수업·공간")
    for month in ("03","04","05"):
        begin("수업 회차")
        choose("class_id",course)
        choose("teacher_id","가상 교사")
        choose("room_id","가상 1교실")
        field("date").fill(f"2026-{month}-12")
        field("start").fill("09:00")
        field("end").fill("09:50")
        field("capacity").fill("1")
        save()
    bill("2026-03","91000")
    main.locator("tr").filter(has_text=name).get_by_role("button",name="수납 등록").click()
    field("date").fill("2026-03-02")
    save()
    attendance("2026-03")
    nav("학생·수강")
    periods = main.locator("tbody tr").filter(has_text=name).filter(has_text=course)
    periods.get_by_role("button",name="재등록",exact=True).click()
    expect(field("student_id").locator("option:checked")).to_contain_text(name)
    expect(field("class_id").locator("option:checked")).to_contain_text(course)
    expect(field("start_date")).to_have_value("")
    field("start_date").fill("2026-03-31")
    dialog.get_by_role("button",name="저장").click()
    expect(dialog.get_by_role("alert")).to_contain_text("겹칩니다")
    field("start_date").fill("2026-05-01")
    field("monthly_fee").fill("92000")
    save()
    expect(periods).to_have_count(2)
    expect(periods.filter(has_text="2026-03-31")).to_contain_text("91,000원")
    nav("수강료")
    begin("월별 청구")
    field("month").fill("2026-04")
    expect(options("enrollment_id",name)).to_have_count(0)
    field("month").fill("2026-03")
    expect(options("enrollment_id",name)).to_have_js_property("disabled",True)
    expect(options("enrollment_id",name)).to_contain_text("이미 청구됨")
    dialog.get_by_role("button",name="닫기").click()
    attendance("2026-04")
    bill("2026-05","92000")
    attendance("2026-05")
    page.reload()
    nav("업무 달력")
    for month,count in [("03",1),("04",0),("05",1)]:
        page.get_by_label("표시 월").fill("2026-"+month)
        main.locator(f'button[aria-label^="2026-{month}-12 "]').click()
        expect(main.locator("tr").filter(has_text=course)).to_contain_text(f"{count} / 1")
    nav("수강료")
    invoices = main.locator("section").filter(has=page.get_by_role("heading",name="월별 청구"))
    bills = invoices.locator("tr").filter(has_text=name)
    expect(bills).to_have_count(2)
    expect(bills.filter(has_text="2026-03-01")).to_contain_text("완납")
    expect(bills.filter(has_text="2026-05-01")).to_contain_text("92,000원")
    expect(main.locator("tr").filter(has_text=name).filter(has_text="2026-03-02")).to_contain_text("91,000원")
    nav("출결·보강")
    present = main.locator("tr").filter(has_text=name).filter(has_text="출석")
    expect(present).to_have_count(2)
    for month in ("03","05"):
        expect(present.filter(has_text=f"2026-{month}-12")).to_contain_text(f"2026-{month}-01")
    print("3월 완납·출석 유지, 4월 좌석·청구 없음, 5월 재등록·청구·출석 및 달력 확인")


def check_view(browser, base, password, output, device, width, height):
    context = browser.new_context(viewport={"width":width,"height":height},locale="ko-KR",
                                  is_mobile=(device=="mobile"), has_touch=(device=="mobile"))
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror",lambda error: errors.append(str(error)))
        page.goto(base)
        page.get_by_label("아이디").fill("qa_browser")
        page.get_by_label("비밀번호").fill(password)
        page.get_by_role("button", name="로그인").click()
        expect(page.locator("#demo")).to_be_visible()
        expect(page.locator("#identity")).to_contain_text("가상")
        nav = page.locator("#navigation button")
        expect(nav.first).to_be_visible()
        labels = nav.all_text_contents()
        for label in labels:
            page.locator("#navigation").get_by_role("button",name=label,exact=True).click()
            expect(page.locator("#main h1")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), label
        page.locator("#navigation").get_by_role("button",name="학생·수강").click()
        page.get_by_role("button",name="학생 추가",exact=True).click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        dialog.get_by_label("이름",exact=True).fill(f"가상 화면검증 {device}")
        dialog.get_by_label("학년",exact=True).fill("초4")
        dialog.get_by_role("button",name="저장",exact=True).click()
        expect(dialog).not_to_be_visible()
        expect(page.locator("#main")).to_contain_text(f"가상 화면검증 {device}")
        page.locator("#navigation").get_by_role("button",name="공개 안내").click()
        page.get_by_role("button",name="공개 안내 추가",exact=True).click()
        day = (date.today() + timedelta(days=20 if device=="pc" else 21)).isoformat()
        dialog.get_by_label("구분").select_option("consultation")
        dialog.get_by_label("날짜").fill(day)
        dialog.get_by_label("시작").fill("19:11")
        dialog.get_by_label("종료").fill("19:31")
        dialog.get_by_role("button",name="저장").click()
        expect(dialog).not_to_be_visible()
        row = page.locator("tr").filter(has_text=day).filter(has_text="19:11")
        row.get_by_role("button",name="승인").click()
        dialog.get_by_label("공개 내용을 검토했습니다").check()
        dialog.get_by_role("button",name="승인",exact=True).click()
        expect(row.get_by_role("button",name="철회")).to_be_visible()
        guest = browser.new_context(viewport={"width":width,"height":height},locale="ko-KR",
                                    is_mobile=(device=="mobile"),has_touch=(device=="mobile"))
        try:
            visitor = guest.new_page()
            visitor.on("pageerror",lambda error: errors.append(str(error)))
            visitor.goto(base + "/api/public/notices")
            expect(visitor.locator("body")).to_contain_text("19:11")
            expect(visitor.locator("body")).not_to_contain_text(f"가상 화면검증 {device}")
            assert visitor.request.get(base + "/api/state").status == 401
            for public_path in ("/public/", "/preview/#academy-calendar"):
                visitor.goto(base + public_path)
                calendar = visitor.locator("#academy-calendar")
                expect(calendar.locator(".an-demo")).to_be_visible()
                expect(calendar).to_contain_text("19:11")
                expect(visitor.locator("body")).not_to_contain_text("가상 화면검증")
                assert visitor.evaluate("document.documentElement.scrollWidth <= innerWidth")
                calendar.locator("select").select_option("reading")
                expect(calendar.locator(".an-event")).to_have_count(1)
                expect(calendar).not_to_contain_text("19:11")
                calendar.locator("select").select_option("")
                expect(calendar.locator(".an-event")).to_have_count(3)
                if output and public_path == "/public/":
                    visitor.evaluate("window.scrollTo(0, 0)")
                    visitor.screenshot(path=output / f"public-{device}.png",full_page=True)
            row.get_by_role("button",name="철회").click()
            dialog.get_by_role("button",name="철회",exact=True).click()
            expect(dialog).not_to_be_visible()
            visitor.reload()
            expect(calendar.locator(".an-event")).to_have_count(2)
            expect(visitor.locator("body")).not_to_contain_text("19:11")
        finally:
            guest.close()
        nav.first.click()
        expect(page.locator("#demo")).to_be_visible()
        if output:
            page.evaluate("window.scrollTo(0, 0)")
            expect(page.locator("#demo")).to_be_in_viewport()
            expect(page.locator("#flash")).to_have_text("", timeout=7500)
            page.screenshot(path=output / f"admin-{device}.png")
        check_student_workflow(page, f"가상 화면검증 {device}")
        check_reentry(page)
        page.get_by_role("button",name="로그아웃").click()
        expect(page.get_by_role("button",name="로그인")).to_be_visible()
        assert not errors, errors
        print(f"{device} {width}×{height} 로그인, 가상 표시, {len(labels)}개 메뉴, 학생·수강, 진도, 청구·수납, 중복 결석, 보강 후보·확정, 공지 승인·철회, 로그아웃 확인")
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots",type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"))
            try:
                for device,width,height in [("pc",1440,1000),("mobile",390,844)]:
                    with fictional_office(Path(folder)/f"{device}.sqlite") as (base,password):
                        check_view(browser,base,password,args.screenshots,device,width,height)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
