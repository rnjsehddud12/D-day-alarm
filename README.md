# D-day Alarm

Windows 화면 우측 상단에 항상 떠 있는 **마감일이 달린 프로젝트 런처**입니다.

- 가장 급한 마감을 D-day로 항상 보여줍니다
- 프로젝트마다 출발 → 경유 → 목적지 단계(마일스톤)를 설정할 수 있습니다
- 프로젝트에 연결한 폴더, 파일, 링크를 클릭 한 번으로 엽니다
- 채용 전형과 자격증 시험 템플릿, 지원 현황 보드처럼 취업 준비에 맞춘 기능을 제공합니다 (예정)

> 개발 중입니다 (v0.1 진행 중, 아직 프로젝트 완료/삭제와 폴더·링크 열기는 없습니다). 기획: [docs/SPEC.md](docs/SPEC.md) · 진행: [docs/ROADMAP.md](docs/ROADMAP.md)

## 실행 (개발용)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m dday_alarm
```

요구 사항: Windows 10/11, Python 3.11+

## 데이터 위치

`%APPDATA%\DdayAlarm\data.json` — 사람이 읽을 수 있는 JSON 파일이라 직접 백업하거나 열어볼 수 있습니다.
