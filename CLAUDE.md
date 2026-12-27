# CLAUDE.md — D-day Alarm

이 파일은 Claude Code가 이 저장소에서 작업할 때 매번 먼저 읽는 프로젝트 안내서입니다.
상세 기획은 `docs/SPEC.md`, 작업 순서는 `docs/ROADMAP.md`에 있습니다.

## 프로젝트 한 줄 요약

**"마감일이 달린 프로젝트 런처"** — Windows 화면 우측 상단에 항상 떠 있는 작은 위젯.
가장 급한 마감(D-day)을 보여주고, 마우스를 올리거나 클릭하면 프로젝트별
마일스톤(출발 → 경유 → 목적지), 진행도, 연결된 폴더/파일/URL 목록이 펼쳐지며 클릭 한 번으로 바로 엽니다.
1차 사용자는 개발자 본인이고, 쓸 만해지면 GitHub에 공개합니다.

## 기술 스택

- **OS**: Windows 10/11 전용 (macOS/Linux 지원은 목표 아님. 단, 순수 로직은 OS 독립적으로 유지)
- **언어**: Python 3.11+
- **GUI**: PySide6-Essentials (Qt 6)
- **테스트**: pytest (+ 필요 시 pytest-qt)
- **린트/포맷**: ruff (`ruff check`, `ruff format`)
- **패키징(v1.0)**: PyInstaller
- **편집기**: VS Code, 터미널은 PowerShell

## 자주 쓰는 명령 (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

python -m dday_alarm          # 앱 실행
pytest                        # 테스트
ruff check . ; ruff format .  # 린트 + 포맷

pip install -e ".[build]"     # 배포 빌드 도구 (PyInstaller)
python scripts\build.py       # dist\DdayAlarm-<버전>-win64.zip 만들기
```

개발 중 실제 데이터를 건드리지 않으려면 `$env:DDAY_ALARM_DATA_DIR = ".\.devdata"` 를 설정하고 실행합니다.

## 디렉토리 구조 (목표)

```
D-day-alarm/
├─ CLAUDE.md
├─ README.md
├─ pyproject.toml
├─ docs/
│  ├─ SPEC.md            # 기능/데이터/UI 상세 기획
│  └─ ROADMAP.md         # 버전별 체크리스트 (작업 순서)
├─ src/dday_alarm/
│  ├─ __main__.py        # 진입점 (python -m dday_alarm)
│  ├─ app.py             # QApplication, 트레이 아이콘, 단일 인스턴스, 타이머
│  ├─ models.py          # dataclass: Project, Milestone, Resource, Settings   ← Qt 금지
│  ├─ storage.py         # JSON 로드/저장, 스키마 버전, 마이그레이션            ← Qt 금지
│  ├─ logic.py           # D-day 계산, 다음 마일스톤, 정렬, 진행도             ← Qt 금지
│  ├─ launcher.py        # 폴더/파일/URL 열기 (os.startfile, webbrowser)
│  ├─ winapi.py          # ctypes로 쓰는 Windows API (전체화면 감지 등)
│  ├─ notifier.py        # 알림 시점 계산                                      ← Qt 금지
│  ├─ commands.py        # Claude가 쓰는 명령(도구)의 정의와 실행               ← Qt 금지
│  ├─ mcp_server.py      # Claude가 실행하는 MCP 서버 (표준 입출력)             ← Qt 금지
│  ├─ ipc.py             # MCP 서버 → 켜진 앱 통신 (이름 있는 파이프)           ← Qt 금지
│  ├─ command_server.py  # 앱 쪽에서 명령을 받는 QLocalServer
│  └─ ui/
│     ├─ theme.py        # 문구 상수, 지금 테마의 색 고르기                    ← Qt 금지
│     ├─ tokens.py       # 두 테마의 색 값 (디자인에서 생성, 직접 고치지 않음)
│     ├─ style.py        # 색을 QColor와 팔레트로 바꾸기, 테마 적용
│     ├─ icon.py         # 앱 아이콘 그리기 (창, 트레이, exe 공용)
│     ├─ dday.py         # D-day 글자와 배지 그리기 (모든 화면 공용)
│     ├─ views.py        # 화면에 그릴 값 계산                                 ← Qt 금지
│     ├─ overlay.py      # 접힌 위젯 (떠 있는 위젯)
│     ├─ edge_widget.py  # 접힌 위젯 (가장자리 숨김: 띠, 빼꼼 탭)
│     ├─ shell.py        # 접힘 ↔ 목록 ↔ 상세 전환, 호버 타이머, 패널 창
│     ├─ expanded_list.py  # 펼친 목록 (왼쪽 개요 + 오른쪽 목록)
│     ├─ overview_panel.py # 요약, 미니 달력, 다가오는 일정
│     ├─ step_preview.py # 목록에서 차후 단계 미리보기
│     ├─ backup_dialog.py # 백업 목록에서 되돌리기
│     ├─ detail_panel.py
│     ├─ settings_dialog.py  # 설정 창
│     ├─ settings_preview.py # 설정 창 안의 접힌 위젯 미리보기
│     ├─ widgets.py      # 패널 공용 부품 (아이콘 버튼, 진행도 막대 등)
│     └─ project_dialog.py
├─ scripts/              # 예시 데이터, 자원 측정
└─ tests/
```

## 아키텍처 규칙 (반드시 지킬 것)

1. **`models.py`, `storage.py`, `logic.py`는 PySide6를 import하지 않는다.**
   순수 Python으로 유지해야 단위 테스트가 쉽고, MCP 서버(`mcp_server.py`)가 Qt 없이 같은 코드를 쓴다. `commands.py`, `ipc.py`, `mcp_server.py`도 마찬가지다.
2. **UI는 데이터를 직접 수정하지 않는다.** UI → (`logic`/`storage`의 함수 호출) → 저장 → UI 갱신 순서로 흐른다.
3. **Windows 전용 호출은 `launcher.py`와 `winapi.py`에만** 둔다. 다른 모듈에 `ctypes`, `os.startfile`, 레지스트리 코드를 흩뿌리지 않는다.
4. **데이터는 사람이 읽을 수 있는 JSON 한 파일**(`%APPDATA%\DdayAlarm\data.json`)에 저장한다.
   - 저장은 원자적으로: `data.json.tmp`에 쓴 뒤 `os.replace`. 직전 버전은 `data.json.bak`로 보관.
   - 파일이 깨져 있으면 앱을 죽이지 말고 `data.corrupt-<timestamp>.json`으로 옮긴 뒤 빈 데이터로 시작하고 사용자에게 알린다.
   - 최상위에 `schema_version`을 둔다. **스키마를 바꿀 때는 먼저 사용자에게 확인을 받고**, 버전을 올리고 `storage.py`에 마이그레이션 함수를 추가한다.
5. **시간 처리**: 마감은 시각까지 저장한다(ISO 8601, 로컬 오프셋 포함, 예: `2026-11-20T17:00:00+09:00`).
   `datetime.now().astimezone()`을 기준으로 한다. 날짜만 입력하면(수정 창의 "시각" 꺼짐) 23:59로 저장하고 화면에서 시각을 숨긴다. 시각을 켜면 00:00부터 고른다.
   D-day는 **달력 날짜 차이**로 계산한다(시각 차이 아님). 세부 규칙은 `docs/SPEC.md` §4 참고.
6. **네트워크 호출 금지**. Claude 연결도 로컬 파이프만 쓰고 AI API를 부르지 않는다. 채용 사이트 스크래핑은 범위 밖이다.
7. **자원을 아낀다.** 부팅 후 항상 켜져 있는 앱이다. 폴링, 타이머, 효과, 의존성을 추가할 때는 `docs/SPEC.md` §10의 목표와 원칙을 지키고 `scripts\measure_resources.ps1`로 확인한다.

## PySide6 / Windows 구현 메모

- 위젯 창 플래그: `FramelessWindowHint | WindowStaysOnTopHint | Tool`.
  `Tool`을 쓰면 작업표시줄과 Alt+Tab에서 숨겨진다. `WA_TranslucentBackground` 사용.
- **완전히 투명한(alpha=0) 픽셀은 마우스 이벤트를 통과시킨다.** hover를 받으려면 배경 알파를 최소 1 이상으로 둔다.
- 트레이 앱이므로 `app.setQuitOnLastWindowClosed(False)`.
- 단일 인스턴스: `QLocalServer`/`QLocalSocket`. 두 번째 실행은 기존 인스턴스를 앞으로 불러오고 종료한다.
  Windows에서는 같은 이름으로 `listen`해도 성공하므로, 연결 확인과 `listen` 사이를 `QLockFile`로 잠근다.
- 위치: `QScreen.availableGeometry()`의 우측 상단에서 여백 16px. 모니터 구성이 바뀌면(`screenRemoved` 등) 화면 안으로 다시 배치한다.
- hover 펼침은 300ms 지연, 마우스가 떠나면 500ms 후 접는다. (스치기만 해도 펼쳐지면 거슬림)
- 보이는 창에 자식을 넣을 때는 바로 `show()`한다. Qt가 표시를 미뤄서 크기가 0으로 계산되고 창이 1px로 줄어든 적이 있다. 내용을 바꿀 때는 `setUpdatesEnabled(False)`로 중간 프레임을 막는다.
- 패널 창은 열 때 만들고 닫으면 없앤다. 창이 뜬 직후에는 Enter가 오지 않을 수 있으니 이벤트만 믿지 말고 커서 위치를 확인한다.
- 바깥 클릭은 `QApplication.activeWindow()`가 비었는지로 판단한다. 수정 창을 닫는 순간에도 활성 창이 잠깐 비므로 바로 판단하지 않는다.
- 숫자 글꼴(Consolas)에 한글을 그리면 대체 글꼴 탐색에 메모리가 약 28MB 든다. 글꼴은 `theme.dday_font_family(text)`로 고른다.
- 갱신: `QTimer`로 60초마다 다시 그린다(자정을 넘기거나 절전에서 깨어난 경우도 이것으로 처리).
- 전체화면 감지: `shell32.SHQueryUserNotificationState` 결과가 `QUNS_BUSY(2)`, `QUNS_RUNNING_D3D_FULL_SCREEN(3)`, `QUNS_PRESENTATION_MODE(4)`이면 위젯을 숨긴다(2초 간격 폴링).
- 열기: 폴더/파일은 `os.startfile`, URL은 `webbrowser.open`. 경로가 없으면 예외로 죽지 말고 항목에 "경로 없음" 표시.

## 코딩 컨벤션

- 식별자(변수/함수/클래스)는 영어, 주석/docstring은 한국어 가능, **UI 문구는 한국어**.
- 타입 힌트를 쓴다. 데이터 클래스는 `@dataclass`(필요 시 `slots=True`).
- UI 문자열은 `ui/theme.py`에 모은다. 색은 `ui/tokens.py`의 이름으로 쓰고(`theme.color`, `style.qcolor`), 테마가 바뀌므로 상수나 기본 인자로 저장하지 않는다.
- 새 로직 함수에는 pytest 테스트를 같이 추가한다. 특히 D-day 계산과 정렬은 경계값(자정, D-0, 지남, 마일스톤 없음)을 테스트한다.
- 외부 의존성 추가는 최소화하고, 추가하면 `pyproject.toml`에 반영하고 이유를 커밋 메시지에 적는다.

## 작업 방식 (Claude Code에게)

1. 작업 시작 전에 `docs/ROADMAP.md`에서 **현재 버전의 체크되지 않은 첫 항목**을 확인하고, 한 번에 한 항목씩 진행한다.
2. 항목이 크면 먼저 계획을 짧게 제시하고 진행한다. 기획이 애매하면 추측하지 말고 질문한다.
3. 끝내기 전에 `ruff check .`와 `pytest`를 통과시킨다. GUI 동작은 사용자가 직접 확인해야 하므로 **수동 확인 방법**을 짧게 알려준다.
4. 완료한 항목은 `docs/ROADMAP.md`에서 `[x]`로 체크한다. 기획이 바뀌면 `docs/SPEC.md`도 함께 고친다.
5. 커밋은 사용자가 요청할 때만. 메시지는 Conventional Commits 형식(`feat:`, `fix:`, `refactor:`, `docs:`, `test:`)으로 쓴다.
6. **하지 말 것**: 현재 로드맵 범위를 넘는 기능을 미리 구현하기, 스키마를 묻지 않고 바꾸기, 사용자 실제 데이터 폴더에 테스트 데이터 쓰기.

## 현재 상태

- 단계: **v0.3 구현 완료(URL 제목 자동 입력만 보류), 사용자가 직접 써 보는 중 (2026-11-06~).** v0.1의 5b번(자동 실행 재부팅 확인), 8번(리소스가 실제로 열리는지), 9번(SPEC §9 수동 확인, 일주일 사용)이 남아 있다.
- 네트워크/API 작업(URL 제목 자동 입력 등)은 후순위. 사용자가 먼저 꺼내기 전에는 시작하지 않는다.
- 다음 할 일: 사용 피드백을 받아 고치고 `docs/ROADMAP.md`에 체크와 피드백을 기록한 뒤 v1.0. 예시 데이터는 `scripts\make_sample_data.py`로 만든다.
