"""개발용 예시 data.json을 만든다. 마감일은 오늘을 기준으로 잡는다.

실제 데이터를 덮어쓰지 않도록 DDAY_ALARM_DATA_DIR이 설정되어 있을 때만 동작한다.

    $env:DDAY_ALARM_DATA_DIR = ".\\.devdata"
    python scripts\\make_sample_data.py
"""

import os
import sys
from datetime import timedelta
from pathlib import Path

from dday_alarm import storage
from dday_alarm.logic import new_resource
from dday_alarm.models import (
    AppData,
    Category,
    Milestone,
    MilestoneKind,
    Project,
    ResourceType,
    now_local,
)


def main() -> int:
    if not os.environ.get(storage.DATA_DIR_ENV):
        print(f"{storage.DATA_DIR_ENV}를 먼저 설정하세요. 실제 데이터를 보호하기 위한 확인입니다.")
        return 1

    today_end = now_local().replace(hour=23, minute=59, second=0)
    repo = Path(__file__).resolve().parent.parent

    def goal(title: str, days: int) -> Milestone:
        return Milestone(kind=MilestoneKind.GOAL, title=title, due=today_end + timedelta(days=days))

    storage.save(
        AppData(
            projects=[
                Project(
                    name="회로이론 과제 3",
                    color="#E86A8A",
                    milestones=[goal("제출", 0)],
                    # 없는 경로가 "경로 없음"으로 표시되는지 확인하는 항목
                    resources=[
                        new_resource(ResourceType.FOLDER, r"C:\없는 폴더\회로이론", "과제 폴더"),
                    ],
                ),
                Project(
                    name="캡스톤 디자인",
                    color="#4F7CFF",
                    milestones=[goal("시제품 시연", 2)],
                    # 같은 종류가 여러 개일 때 선택 창이 뜨는지 확인하는 항목
                    resources=[
                        new_resource(ResourceType.FOLDER, str(repo), "프로젝트 폴더"),
                        new_resource(ResourceType.FILE, str(repo / "README.md")),
                        new_resource(ResourceType.FILE, str(repo / "docs" / "SPEC.md")),
                        new_resource(ResourceType.FILE, str(repo / "없는 파일.pdf")),
                        new_resource(ResourceType.URL, "https://example.com", "참고 링크"),
                    ],
                ),
                Project(
                    name="전기기사 필기",
                    color="#2EB8A6",
                    category=Category.EXAM,
                    milestones=[goal("접수 마감", 6)],
                ),
                Project(
                    name="삼성전자 DS 하반기",
                    color="#9B7BE8",
                    category=Category.JOB,
                    milestones=[goal("서류 마감", 15)],
                ),
                Project(name="포트폴리오 정리", color="#D9A441"),
            ]
        )
    )
    print(f"예시 데이터를 저장했습니다: {storage.data_path()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
