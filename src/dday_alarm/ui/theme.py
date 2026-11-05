"""UI 문구와 색상 상수."""

from dday_alarm.logic import Urgency

APP_NAME = "D-day Alarm"

TRAY_ICON_COLOR = "#4F7CFF"
TRAY_ICON_TEXT_COLOR = "#FFFFFF"

OVERLAY_BACKGROUND_RGB = (21, 24, 29)
OVERLAY_BORDER_RGBA = (255, 255, 255, 31)
OVERLAY_TEXT_COLOR = "#F1F3F5"
OVERLAY_MUTED_COLOR = "#AAB3BE"
OVERLAY_EMPTY_COLOR = "#8FD0A8"
FONT_FAMILY = "Malgun Gothic"
FONT_FAMILY_DDAY = "Consolas"

# 임박도별 D-day (글자색, 배경색). 배경이 None이면 배지 없이 글자만 그린다.
URGENCY_COLORS: dict[Urgency, tuple[str, str | None]] = {
    Urgency.NONE: (OVERLAY_MUTED_COLOR, None),
    Urgency.CALM: ("#8FD0A8", None),
    Urgency.SOON: ("#FFC46B", None),
    Urgency.URGENT: ("#FF8F4D", None),
    Urgency.TODAY: ("#FFFFFF", "#D92D30"),
    Urgency.OVERDUE: ("#FFFFFF", "#D92D30"),
}

TEXT_NEW_PROJECT = "새 프로젝트"
TEXT_HIDE_WIDGET = "위젯 숨기기"
TEXT_SHOW_WIDGET = "위젯 보이기"
TEXT_ALWAYS_ON_TOP = "항상 위에 표시"
TEXT_DDAY_SHOW_MINUTES = "D-day 당일 남은 시간 표시"
TEXT_AUTOSTART = "컴퓨터 시작 시 실행"
TEXT_QUIT = "종료"
TEXT_SAVE_FAILED = "설정을 저장하지 못했습니다. 다시 켜면 이전 설정으로 돌아갑니다."
TEXT_AUTOSTART_FAILED = "컴퓨터 시작 시 실행 설정을 바꾸지 못했습니다."
TEXT_NO_PROJECTS = "진행 중인 프로젝트 없음"
TEXT_NOTHING_TO_DO = "할 일 없음"
TEXT_MORE_PROJECTS = "외 {count}개"
TEXT_OVERDUE_SUFFIX = "지남"
TEXT_CORRUPT_DATA = (
    "데이터 파일을 읽을 수 없어 빈 상태로 시작합니다.\n원본은 여기에 보관했습니다:\n{path}"
)
TEXT_UNREADABLE_DATA = (
    "데이터 파일을 열 수 없어 앱을 종료합니다. 파일은 그대로 두었습니다.\n{path}\n\n{error}"
)
