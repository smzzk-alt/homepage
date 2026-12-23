# 하나수학앤독서학원 업무실 운영 인수

저장소 루트에서 명령을 실행한다. 업무실은 Python과 SQLite를 쓰는 별도 서비스다. 공개 홈페이지의 정적 호스팅에는 관리자 서비스나 DB를 올리지 않는다.

## 가상 환경 시작

검증한 환경은 Python 3.12.16, FastAPI 0.141.1, Uvicorn 0.52.1이다. `--db`는 항상 하위 명령 앞에 쓴다. 아래 명령은 저장소 밖의 가상 DB를 만들고 직원용 로그인 계정을 한 개 등록한다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r admin/requirements.txt
demo_db="$HOME/.local/share/hana-office-demo/office.sqlite"
python -m admin.server --db "$demo_db" init --demo
python -m admin.server --db "$demo_db" user demo-admin admin "가상 관리자"
python -m admin.server --db "$demo_db" serve --port 8080
```

브라우저에서 `http://127.0.0.1:8080/`를 열고 로그인한다. 상단에 **가상 데이터**가 표시된다. 초기 DB는 비어 있다. 테스트 예시와 화면 캡처는 아래 브라우저 검증 명령이 별도 임시 DB에 생성한다.

## 운영 DB와 직원 계정

운영 DB에는 별도 비공개 지속 볼륨을 사용한다. 아래 경로는 서비스 계정만 사용할 수 있는 디렉터리의 예시다. 운영자와 교사에게 각자의 계정을 발급한다. 비밀번호는 명령 실행 중 두 번 입력하며 최소 12자다.

```sh
office_db="/var/lib/hana-office/office.sqlite"
python -m admin.server --db "$office_db" init
python -m admin.server --db "$office_db" user director admin "원장"
python -m admin.server --db "$office_db" user teacher01 teacher "담당 교사"
```

| 권한 | 업무 범위 |
| --- | --- |
| 관리자 | 등록·수강, 수업·교실·교사, 보강 확정, 청구·수납, 공개 안내 승인·철회 |
| 교사 | 학생·수업 및 교육 기록 조회, 진도·출결 입력과 결석 접수. 보호자 연락처·수강료·청구·수납 자료는 조회 대상에서 제외 |

계정 퇴직·정지 시 `python -m admin.server --db "$office_db" disable teacher01`을 쓴다. 비밀번호 재설정은 `python -m admin.server --db "$office_db" password teacher01`이다. **재설정하면 정지했던 계정도 활성화된다.** 두 명령 모두 해당 직원의 기존 로그인 세션을 종료한다.

## 업무 규칙

- **보강**은 같은 수강·원래 정규 회차의 결석을 한 건으로 모으고 접수 경로를 함께 기록한다. 과목·수준, 일시, 빈자리와 학생의 다른 일정을 기준으로 후보를 찾는다. 가능 시간이 미정이면 가족과 시간을 정해 입력한다. 가족 동의와 담당자 확인을 거쳐야 확정되며 변경·취소 이력이 남는다.
- **수강료**는 수강별 월 청구액에서 수납액과 정정액을 반영해 미납·일부 수납·완납으로 표시한다. 잘못 입력한 수납액은 사유와 함께 정정해 원기록을 보존한다. 수납 입력만 지원하며 실결제와 문자·메신저 전송 연동은 제공하지 않는다.
- **공개 일정**은 관리자가 별도로 작성한 초안을 검토해 승인하면 표시된다. 수정하면 재승인이 필요하고 철회하면 공개 목록에서 빠진다. 비로그인 `GET /api/public/notices`는 가상 여부와 한국 시간 기준 오늘 이후 승인 일정의 종류·날짜·시작·종료만 제공한다.

## 검증과 배포 인수

가상 데이터로 API와 브라우저를 검증한다. 테스트에 사용한 추가 패키지는 HTTPX 0.28.1과 Python Playwright 1.62.0이다. 두 번째 테스트는 Chromium 실행 파일이 필요하다.

```sh
python -m pip install httpx==0.28.1 playwright==1.62.0
python -m unittest discover -s tests -p test_office.py -v
python -m playwright install chromium
CHROMIUM_PATH="$(python -c 'from playwright.sync_api import sync_playwright; p=sync_playwright().start(); print(p.chromium.executable_path); p.stop()')" \
  PYTHONPATH=. python tests/office_browser.py --screenshots ../office-previews
```

이미 설치한 Chromium이 있다면 `CHROMIUM_PATH`에 실제 실행 파일 경로를 지정한다. 브라우저 검증은 각각 독립된 가상 DB에서 로그인·8개 메뉴·학생 및 수강 등록·단원별 진도·월 청구와 부분 수납·중복 결석·정규 우선 보강 확정·재조회·공지 승인과 철회·로그아웃을 확인하고 PC 및 모바일 PNG를 저장한다.

운영 전에는 신뢰할 수 있는 TLS 역방향 프록시, 직원별 계정, 비공개 지속 볼륨과 백업·복구 담당자를 준비한다. 같은 호스트의 프록시가 외부 도메인과 HTTPS 정보를 전달하도록 설정한 뒤 다음 예시의 주소를 실제 관리 도메인으로 바꾼다.

```sh
python -m admin.server --db "$office_db" serve --port 8080 --origin https://office.example.org
```

SQLite 백업 API 또는 쓰기를 멈춘 상태에서 일관된 백업을 별도 비공개 저장소에 보관한다. 운영 전 격리된 경로에 복원해 무결성, 로그인과 대표 업무 기록을 확인한다. 복구·검증용 사본에도 운영 DB와 같은 접근 제한을 적용한다.

공개 안내 화면 `/public/`과 가상 DB 전용 홈페이지 미리보기 `/preview/`는 같은 서버의 `/api/public/notices`에서 승인된 일정을 읽는다. 미리보기에서 모집·특강 안내 아래의 학원 일정을 확인한다. 공개 목록은 로그인 쿠키를 보내지 않는다.

GitHub Pages의 기본 설정은 외부 서버에 연결하지 않는다. 운영 서버와 공개 범위를 승인한 뒤 `docs/index.html`의 `data-notice-source`에 공개 전용 HTTPS 주소(예시 `https://office.example.org/api/public/notices`)를 지정한다. API 키나 관리자 로그인 정보는 넣지 않는다. 연결을 설정하지 않았거나 승인된 일정이 없을 때는 기존 수업 문의 안내만 표시한다. 운영 전 실제 공개 주소에서 승인·수정·철회 반영과 비로그인 응답의 항목을 확인한다. 운영 DB는 `/preview/`를 제공하지 않는다.
