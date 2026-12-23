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
