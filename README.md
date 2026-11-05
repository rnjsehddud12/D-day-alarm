# D-day Alarm

Windows 화면 우측 상단에 항상 떠 있는 **마감일이 달린 프로젝트 런처**입니다.

- 가장 급한 마감을 D-day로 항상 보여줍니다
- 프로젝트에 연결한 폴더, 파일, 링크를 클릭 한 번으로 엽니다
- 컴퓨터를 켜면 콘솔 창 없이 자동으로 실행되도록 설정할 수 있습니다
- 항상 켜 두어도 부담이 없도록 자원을 아낍니다 (메모리 약 30MB, 유휴 CPU 0.05% 이하)

예정: 출발 → 경유 → 목적지 단계(마일스톤), 펼침 목록과 상세 패널, 마감 알림(v0.2), 채용 전형과 자격증 시험 템플릿, 지원 현황 보드(v0.3)

> 개발 중입니다 (v0.1 마무리 단계). 기획: [docs/SPEC.md](docs/SPEC.md) · 진행: [docs/ROADMAP.md](docs/ROADMAP.md)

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
| 프로젝트 추가 | 위젯이나 트레이 아이콘 우클릭 → 새 프로젝트 (`할 일 없음`이면 위젯 클릭) |
| 수정, 완료, 삭제 | 위젯의 프로젝트 행 우클릭 |
| 폴더, 파일, 링크 열기 | 위젯 행의 아이콘 클릭 (같은 종류가 여러 개면 선택 창이 뜹니다) |
| 위젯 숨기기, 항상 위 표시, 남은 시간 표시 | 트레이 아이콘 우클릭 |
| 컴퓨터 시작 시 실행 | 트레이 아이콘 우클릭 → 컴퓨터 시작 시 실행 |
| 위젯 다시 불러오기 | 트레이 아이콘 클릭 |
| 종료 | 트레이 아이콘 우클릭 → 종료 |

## 데이터 위치

모두 `%APPDATA%\DdayAlarm`에 있습니다.

- `data.json`: 사람이 읽을 수 있는 JSON 파일이라 직접 백업하거나 열어볼 수 있습니다
- `data.json.bak`: 직전 저장 내용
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
