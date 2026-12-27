# D-day Alarm

Windows 화면 우측 상단에 항상 떠 있는 **마감일이 달린 프로젝트 런처**입니다.

- 가장 급한 마감을 D-day로 항상 보여주고, 마우스를 올리면 전체 목록이 펼쳐집니다
- 프로젝트마다 출발 → 경유 → 목적지 단계를 두고 진행도를 봅니다
- 프로젝트에 연결한 폴더, 파일, 링크를 클릭 한 번으로 엽니다
- 마감 72시간, 24시간, 3시간 전에 알려줍니다
- 떠 있는 위젯과 가장자리에 숨는 방식 중에 고를 수 있고, 전체화면 앱에서는 자동으로 숨습니다
- 컴퓨터를 켜면 콘솔 창 없이 자동으로 실행되도록 설정할 수 있습니다
- 항상 켜 두어도 부담이 없도록 자원을 아낍니다 (메모리 약 30MB, 유휴 CPU 0.05% 이하)
- 접수 시작이나 설명회처럼 지나가면 되는 일정은 때가 지나면 저절로 완료되고 다음 단계로 넘어갑니다
- 하루 한 번 자동으로 백업하고, 목록에서 골라 되돌릴 수 있습니다
- Claude에게 말해서 일정, 단계, 폴더와 링크를 추가하고 고칠 수 있습니다

![펼친 목록: 왼쪽에 달력, 오른쪽에 프로젝트와 D-day](docs/intro/dark-list.png)

| 접힌 위젯 | 상세 화면 | 밝은 테마 |
|---|---|---|
| <img src="docs/intro/dark-widget.png" width="260" alt="접힌 위젯"> | <img src="docs/intro/dark-detail.png" width="230" alt="상세 화면"> | <img src="docs/intro/light-list.png" width="320" alt="밝은 테마"> |

## 설치

Windows 10/11 (64비트)에서 쓸 수 있고, Python은 필요 없습니다.

1. [Releases](https://github.com/rnjsehddud12/D-day-alarm/releases)에서 `DdayAlarm-<버전>-win64.zip`을 받습니다.
2. 압축을 풀고 `DdayAlarm` 폴더를 계속 둘 곳으로 옮깁니다.
3. `DdayAlarm.exe`를 실행합니다. 코드 서명이 없어서 "Windows의 PC 보호" 창이 뜰 수 있습니다. 직접 받은 파일이 맞으면 추가 정보 → 실행을 누릅니다.

업데이트와 삭제 방법은 폴더 안의 `사용법.txt`에 있습니다.

> 초기 버전입니다. 기획: [docs/SPEC.md](docs/SPEC.md) · 진행: [docs/ROADMAP.md](docs/ROADMAP.md)

## 실행 (개발용)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m dday_alarm
```

요구 사항: Windows 10/11, Python 3.11+

## 사용법

| 하고 싶은 일 | 방법 |
|---|---|
| 전체 목록 보기 | 위젯에 마우스 올리기 |
| 상세 보기 (타임라인, 진행도, 연결 목록) | 프로젝트 행 클릭 |
| 프로젝트 추가 | 목록의 `+`, 위젯이나 트레이 아이콘 우클릭 → 새 프로젝트 (`할 일 없음`이면 위젯 클릭) |
| 수정, 완료, 삭제 | 프로젝트 행 우클릭 또는 상세 패널 |
| 여러 개 한 번에 처리 | 목록의 체크박스로 고르고 아래쪽 버튼 |
| 단계 완료 표시 | 상세 패널의 단계 클릭 |
| 다음 단계들 미리 보기 | 펼친 목록에서 진행도 아래 현재 단계에 마우스 올리기 |
| 지나면 저절로 완료되는 일정 | 프로젝트 수정 → 단계의 "지나면 완료" 켜기 |
| 메모 | 상세 패널 아래쪽 메모 칸 (자동 저장) |
| 폴더, 파일, 링크 연결 | 추가/수정 창, 또는 탐색기나 브라우저에서 위젯의 행으로 끌어다 놓기 |
| 폴더, 파일, 링크 열기 | 목록의 아이콘 또는 상세 패널의 항목 클릭 |
| 위치 옮기기 | 위젯 끌기 (설정에서 초기화) |
| 위젯 다시 불러오기 | 트레이 아이콘 클릭 |
| 표시 방식, 표시 개수, 불투명도, 알림 시점, 시작 시 실행 등 | 트레이 아이콘 우클릭 → 설정 |
| 완료하거나 보관한 프로젝트 되돌리기 | 트레이 아이콘 우클릭 → 보관함 |
| 채용 지원 현황 보기 | 트레이 아이콘 우클릭 → 지원 현황 |
| 데이터 내보내기, 가져오기, 백업에서 되돌리기 | 트레이 아이콘 우클릭 → 설정 → 데이터 |
| 종료 | 트레이 아이콘 우클릭 → 종료 |

## Claude와 연결

> 아직 소스로 설치했을 때만 됩니다. 배포용 exe에는 들어 있지 않습니다.

Claude Code에 한 번 등록하면 평소 대화로 일정을 다룰 수 있습니다. 앱이 API를 따로 호출하지 않으므로 API 키가 필요 없습니다.
프로젝트 폴더에서 PowerShell로 실행합니다.

```powershell
claude mcp add --scope user dday-alarm -- "$PWD\.venv\Scripts\python.exe" -m dday_alarm.mcp_server
```

새 대화를 열고 이렇게 말해 보세요.

- "D-day에 토익 시험 1월 20일로 추가하고, 그때까지 공부 로드맵도 채워 줘"
- "캡스톤에 C:\work\capstone 폴더랑 이 링크 연결해 줘"
- "이번 주에 끝낼 일 뭐 있어?"

삭제하거나 메모를 덮어쓰기 전 상태는 자동으로 백업됩니다. 되돌리려면 설정 → 데이터 → 백업에서 되돌리기에서 고릅니다.
프로젝트 폴더를 옮기면 `claude mcp remove --scope user dday-alarm` 뒤에 다시 등록합니다. 해제할 때도 같은 명령을 씁니다.

## 데이터 위치

모두 `%APPDATA%\DdayAlarm`에 있습니다.

- `data.json`: 사람이 읽을 수 있는 JSON 파일이라 직접 백업하거나 열어볼 수 있습니다
- `data.json.bak`: 직전 저장 내용
- `backups\data-<날짜>.json`: 그날 처음 바뀌기 전 상태 (하루 하나, 최근 10개)
- `backups\before-import-<시각>.json`: 가져오기 직전 상태 (최근 10개)
- `backups\before-claude-<시각>.json`: Claude가 지우거나 메모를 덮어쓰기 직전 상태 (최근 10개)
- `data.corrupt-<시각>.json`: 읽을 수 없어서 옮겨 둔 파일
- `dday_alarm.log`: 오류 기록 (최대 256KB)

## 개발

```powershell
pytest                            # 테스트
ruff check . ; ruff format .      # 린트와 포맷

# 실제 데이터를 건드리지 않고 실행
$env:DDAY_ALARM_DATA_DIR = ".\.devdata"
python scripts\make_sample_data.py
python -m dday_alarm

.\scripts\measure_resources.ps1   # 자원 사용량 측정 (목표: docs/SPEC.md §10)
```

## 라이선스

[MIT](LICENSE). 배포용 zip에 함께 들어가는 Qt 6 / PySide6는 LGPL v3이며, 전문은 zip의 `licenses` 폴더에 있습니다.
