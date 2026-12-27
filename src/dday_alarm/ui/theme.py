"""UI 문구와 지금 테마의 색. Qt를 import하지 않는다."""

from dday_alarm.board import JobStage
from dday_alarm.logic import Urgency
from dday_alarm.models import Category, MilestoneKind, ResourceType, Theme
from dday_alarm.storage import CLAUDE_BACKUP_PREFIX, DAILY_BACKUP_PREFIX, IMPORT_BACKUP_PREFIX
from dday_alarm.ui.tokens import THEMES

APP_NAME = "D-day Alarm"

FONT_FAMILY = "Malgun Gothic"
FONT_FAMILY_DDAY = "Consolas"
# 한글 자모, 호환 자모, 완성형 음절
HANGUL_RANGES = ((0x1100, 0x11FF), (0x3130, 0x318F), (0xAC00, 0xD7A3))


def dday_font_family(text: str) -> str:
    """숫자 글꼴로 그릴 글자의 글꼴. Consolas에는 한글이 없다.

    한글을 Consolas로 그리면 Qt가 대체 글꼴을 찾느라 메모리를 약 28MB 더 쓴다(SPEC §10).
    """
    for char in text:
        code = ord(char)
        if any(start <= code <= end for start, end in HANGUL_RANGES):
            return FONT_FAMILY
    return FONT_FAMILY_DDAY


_active = Theme.DARK


def set_theme(selected: Theme) -> None:
    """앞으로 color()가 돌려줄 테마를 바꾼다. 화면은 style.apply_theme으로 바꾼다."""
    global _active
    _active = selected


def active_theme() -> Theme:
    return _active


def color(token: str) -> str:
    """지금 테마의 색. 이름과 쓰임은 tokens.py에 있다. 바뀔 수 있으므로 그릴 때마다 부른다."""
    return THEMES[_active][token]


# 임박도별 D-day 글자색 토큰
URGENCY_TOKENS: dict[Urgency, str] = {
    Urgency.NONE: "u_none",
    Urgency.CALM: "u_relaxed",
    Urgency.SOON: "u_coming",
    Urgency.URGENT: "u_near",
    Urgency.TODAY: "u_red",
    Urgency.OVERDUE: "u_red",
}
# 배지로 강조하는 임박도 (배경 토큰, 테두리 토큰). 나머지는 글자만 그린다.
URGENCY_BADGES: dict[Urgency, tuple[str, str]] = {
    Urgency.TODAY: ("b_today_bg", "b_today_rule"),
    Urgency.OVERDUE: ("b_over_bg", "b_over_rule"),
}
PANEL_MIN_ALPHA = 240

# 프로젝트 색상 선택지 (색, 스크린 리더용 이름). 첫 번째가 기본값이다.
PROJECT_COLORS: list[tuple[str, str]] = [
    ("#4F7CFF", "파랑"),
    ("#2EB8A6", "청록"),
    ("#9B7BE8", "보라"),
    ("#E86A8A", "분홍"),
    ("#D9A441", "노랑"),
    ("#8A97A6", "회색"),
]

TEXT_NOTIFY_TITLE = "마감이 다가옵니다"
TEXT_ACTIVE = "진행 중"
TEXT_SELECTED_COUNT = "{count}개 선택"
TEXT_SELECT_PROJECT = "{name} 선택"
TEXT_SELECT_ALL = "전체 선택"
TEXT_CLEAR_SELECTION = "선택 해제"
TEXT_COMPLETE_STEP = "단계 완료"
TEXT_COMPLETE_STEP_HINT = "선택한 프로젝트의 현재 단계를 완료합니다"
TEXT_COMPLETE_PROJECT = "프로젝트 완료"
TEXT_COMPLETE_PROJECT_HINT = "선택한 프로젝트 전체를 완료 처리합니다"
TEXT_DELETE_CONFIRM_MANY = (
    "다음 {count}개 프로젝트를 삭제할까요?\n\n{names}\n\n삭제하면 되돌릴 수 없습니다."
)
TEXT_SUMMARY_OVERDUE = "지난 마감"
TEXT_SUMMARY_TODAY = "오늘"
TEXT_SUMMARY_WEEK = "7일 이내"
TEXT_CALENDAR = "마감 달력"
TEXT_DAY_EMPTY = "이 날은 마감 단계가 없습니다"
TEXT_UPCOMING = "다가오는 일정"
TEXT_NEXT_FROM_DAY = "이날부터 다음 마감까지"
TEXT_STEP_POSITION = "단계 {index}/{total}"
TEXT_NO_DUE_LINE = "마감이 정해지지 않았습니다"
TEXT_ALL_STEPS_DONE = "모든 단계 완료"
TEXT_STEP_DONE = "완료"
TEXT_BACK_TO_LIST = "목록으로"
TEXT_PIN = "맨 위에 고정"
TEXT_CLOSE = "닫기 (Esc)"
TEXT_ALL_DONE_SUGGESTION = "모든 단계를 끝냈습니다. 프로젝트를 완료할까요?"
TEXT_FINISH_PROJECT = "완료 처리"
TEXT_PROGRESS = "진행도 {text}"
TEXT_MODE_STEPS = "단계"
TEXT_MODE_TIME = "시간"
TEXT_RESOURCE_SECTION = "연결된 항목"
TEXT_NO_RESOURCES = "연결된 폴더, 파일, 링크가 없습니다."
TEXT_OPEN_ALL = "모두 열기"
TEXT_OPEN_ALL_MISSING = "경로 없음 {count}개는 열지 않았습니다"
TEXT_ARCHIVE = "보관"
TEXT_ARCHIVE_TITLE = "보관함"
TEXT_BOARD = "지원 현황"
TEXT_BOARD_HINT = "진행 중인 카드를 누르면 상세 패널이 열립니다."
TEXT_BOARD_EMPTY = (
    "분류가 '채용'인 프로젝트가 없습니다. 채용 템플릿을 쓰거나 수정 창에서 분류를 바꾸세요."
)
TEXT_MEMO = "메모"
TEXT_MEMO_PLACEHOLDER = "자유롭게 적어 두세요. 자동으로 저장됩니다."
TEXT_FIELD_CATEGORY = "분류"
TEXT_ARCHIVE_EMPTY = "완료하거나 보관한 프로젝트가 없습니다."
TEXT_STATUS_DONE = "완료"
TEXT_STATUS_ARCHIVED = "보관"
TEXT_LAST_DUE = "마지막 마감 {due}"
TEXT_RESTORE = "복원"
TEXT_DELETE_FOREVER = "영구 삭제"
TEXT_CLOSE_WINDOW = "닫기"
TEXT_NEW_PROJECT = "새 프로젝트"
TEXT_ADD_PROJECT_HINT = "+ 새 프로젝트"
TEXT_EDIT_PROJECT = "프로젝트 수정"
TEXT_EDIT = "수정"
TEXT_COMPLETE = "완료"
TEXT_DELETE = "삭제"
TEXT_DELETE_CONFIRM = "'{name}' 프로젝트를 삭제할까요?\n삭제하면 되돌릴 수 없습니다."
TEXT_FIELD_NAME = "이름"
TEXT_FIELD_NAME_PLACEHOLDER = "예: 캡스톤 디자인"
TEXT_FIELD_COLOR = "색상"
TEXT_FIELD_MILESTONE = "단계 이름"
TEXT_MILESTONES = "마감 단계"
TEXT_TEMPLATE = "템플릿"
TEXT_NO_TEMPLATE = "선택 안 함"
TEXT_MILESTONE_KIND = "단계 종류"
TEXT_MILESTONE_REMOVE = "단계 삭제"
TEXT_MILESTONE_HAS_TIME = "시각"
TEXT_MILESTONE_HAS_TIME_HINT = "끄면 날짜만 정하고, 그날이 끝날 때까지를 마감으로 봅니다."
TEXT_MILESTONE_AUTO = "지나면 완료"
TEXT_MILESTONE_AUTO_HINT = (
    "접수 시작, 설명회처럼 직접 끝낼 일이 아닌 일정에 켜세요.\n"
    "때가 지나면 저절로 완료되고 다음 단계로 넘어갑니다."
)
TEXT_MILESTONE_AUTO_NOTE = "지나면 자동 완료"
TEXT_ADD_MILESTONE = "단계 추가"
MILESTONE_KIND_NAMES: dict[MilestoneKind, str] = {
    MilestoneKind.START: "출발",
    MilestoneKind.WAYPOINT: "경유",
    MilestoneKind.GOAL: "목적지",
}
TEXT_NAME_REQUIRED = "이름을 입력하세요."
TEXT_SAVE = "저장"
TEXT_CANCEL = "취소"
TEXT_COLOR_CUSTOM = "사용자 지정"
JOB_STAGE_NAMES: dict[JobStage, str] = {
    JobStage.APPLIED: "지원",
    JobStage.DOCUMENT_PASSED: "서류 합격",
    JobStage.INTERVIEW: "면접",
    JobStage.OFFER: "최종 합격",
    JobStage.REJECTED: "탈락",
}
CATEGORY_NAMES: dict[Category, str] = {
    Category.GENERAL: "일반",
    Category.JOB: "채용",
    Category.EXAM: "시험",
    Category.STUDY: "공부",
}
RESOURCE_TYPE_NAMES: dict[ResourceType, str] = {
    ResourceType.FOLDER: "폴더",
    ResourceType.FILE: "파일",
    ResourceType.URL: "링크",
}
TEXT_RESOURCES = "연결"
TEXT_RESOURCE_COUNT = "{type_name} {count}개"
TEXT_RESOURCE_LABEL = "표시 이름"
TEXT_RESOURCE_REMOVE = "연결 삭제"
TEXT_PICK_FOLDER = "폴더 선택"
TEXT_PICK_FILE = "파일 선택"
TEXT_ADD_LINK = "링크 추가"
TEXT_LINK_PLACEHOLDER = "https://"
TEXT_LINK_INVALID = "올바른 링크를 입력하세요."
TEXT_CHOOSER_TITLE = "열 {type_name} 선택"
TEXT_PATH_MISSING = "경로 없음"
TEXT_OPEN_FAILED = "열 수 없음"
TEXT_DROP_ADDED = "{name}에 {count}개를 연결했습니다"
TEXT_DROP_ALREADY = "이미 연결된 항목입니다"
TEXT_DROP_CHOOSE = "어느 프로젝트에 연결할까요?"
TEXT_DROP_NO_PROJECT = "먼저 프로젝트를 만드세요"
TEXT_HIDE_WIDGET = "위젯 숨기기"
TEXT_SHOW_WIDGET = "위젯 보이기"
TEXT_EDGE_MODE = "가장자리에 숨기기"
TEXT_ALWAYS_ON_TOP = "항상 위에 표시"
TEXT_SETTINGS = "설정"
TEXT_SETTINGS_SAVED_HINT = "바꾸면 바로 저장됩니다."
TEXT_GROUP_LOOK = "화면"
TEXT_GROUP_BEHAVIOR = "동작"
TEXT_THEME = "테마"
THEME_NAMES: dict[Theme, str] = {
    Theme.DARK: "어둡게",
    Theme.LIGHT: "밝게",
}
TEXT_DISPLAY_MODE = "표시 방식"
TEXT_MODE_FLOATING = "떠 있는 위젯"
TEXT_MAX_VISIBLE = "접힌 위젯"
TEXT_COUNT_SUFFIX = "개"
TEXT_SHOW_LIMITED = "최대"
TEXT_SHOW_LIMITED_TAIL = '까지 보이고 나머지는 "외 N개"'
TEXT_SHOW_ALL = "프로젝트 모두 보이기 ({rows}개가 넘으면 스크롤)"
TEXT_OPACITY = "불투명도"
TEXT_PREVIEW = "미리보기 (예시 일정)"
# 설정 창 미리보기의 바탕화면. 사용자의 배경화면을 흉내 낸 것이라 테마를 따르지 않는다.
PREVIEW_DESKTOP = "#3D59B0"
PREVIEW_PAGE = "#FFFFFF"
PREVIEW_PAGE_TEXT = "#8A93A3"
PREVIEW_CAPTION = "#FFFFFF"
# 이름, 단계, 색, 오늘부터 남은 날
PREVIEW_PROJECTS = [
    ("회로이론 과제", "제출", "#E86A8A", 0),
    ("캡스톤 디자인", "시제품 시연", "#4F7CFF", 2),
    ("토익 시험", "실전 모의고사", "#2BB8A3", 5),
    ("공채 지원", "서류 마감", "#9B7BE8", 9),
    ("전자회로 시험", "기말고사", "#DDA544", 12),
    ("동아리 발표", "자료 완성", "#4F7CFF", 15),
    ("자격증 접수", "원서 접수", "#E86A8A", 20),
    ("졸업 논문", "초안 제출", "#2BB8A3", 27),
    ("인턴 면접", "1차 면접", "#9B7BE8", 33),
    ("포트폴리오", "정리 완료", "#DDA544", 40),
    ("영어 회화", "수료", "#4F7CFF", 52),
    ("여행 준비", "예약 마감", "#E86A8A", 60),
]
TEXT_NOTIFY = "마감 알림"
TEXT_NOTIFY_HOUR = "날짜만 정한 마감은"
TEXT_NOTIFY_HOUR_SUFFIX = "시"
TEXT_NOTIFY_HOUR_TAIL = "에 알림"
TEXT_NOTIFY_HOUR_HINT = (
    "3일 전과 1일 전은 그날의 이 시각에 알립니다.\n"
    "3시간 전과 1시간 전은 마감 당일 이 시각에 한 번 알립니다.\n"
    "시각까지 정한 마감은 그 시각을 기준으로 알립니다."
)
TEXT_POSITION = "위치"
TEXT_DDAY_SHOW_MINUTES = "D-day 당일 남은 시간 표시"
TEXT_AUTOSTART = "컴퓨터 시작 시 실행"
TEXT_HIDE_ON_FULLSCREEN = "전체화면에서 자동 숨기기"
TEXT_RESET_POSITION = "위젯 위치 초기화"
TEXT_DATA = "데이터"
TEXT_EXPORT = "내보내기"
TEXT_IMPORT = "가져오기"
TEXT_BACKUP_HINT = "하루 한 번 자동으로 백업합니다 (최근 {count}개)."
TEXT_BACKUPS = "백업에서 되돌리기"
TEXT_BACKUPS_EMPTY = "아직 백업이 없습니다."
TEXT_ROLL_BACK = "되돌리기"
TEXT_BACKUP_DETAIL = "{kind} · 프로젝트 {count}개"
BACKUP_KIND_NAMES: dict[str, str] = {
    DAILY_BACKUP_PREFIX: "자동 백업",
    IMPORT_BACKUP_PREFIX: "가져오기나 되돌리기 직전",
    CLAUDE_BACKUP_PREFIX: "Claude가 바꾸기 직전",
}
TEXT_DATA_FILE_FILTER = "D-day Alarm 데이터 (*.json)"
TEXT_EXPORT_FILE_NAME = "DdayAlarm-{date}.json"
TEXT_EXPORT_DONE = "내보냈습니다.\n{path}"
TEXT_EXPORT_FAILED = "내보내지 못했습니다.\n{error}"
TEXT_IMPORT_CONFIRM = (
    "지금 데이터를 이 파일의 내용으로 바꿀까요?\n{path}\n\n"
    "프로젝트: 지금 {current}개 → 바꾼 뒤 {incoming}개 (완료, 보관 포함)\n"
    "설정도 함께 바뀝니다. 지금 상태는 백업 폴더에 남겨 둡니다."
)
TEXT_IMPORT_DONE = "바꿨습니다. 이전 상태는 여기에 있습니다.\n{path}"
TEXT_IMPORT_INVALID = (
    "D-day Alarm 데이터 파일이 아니거나 내용이 잘못되어 가져오지 않았습니다.\n{path}"
)
TEXT_IMPORT_FAILED = "가져오지 못했습니다. 지금 데이터는 그대로입니다.\n{error}"
TEXT_IMPORT_BUSY = "열려 있는 프로젝트 창을 먼저 닫아 주세요."
TEXT_CLAUDE_BUSY = "앱에 프로젝트 창이 열려 있어 바꾸지 않았습니다. 창을 닫고 다시 시도하세요."
TEXT_QUIT = "종료"
TEXT_SAVE_FAILED = "저장하지 못했습니다. 앱을 다시 켜면 이번 변경 내용이 사라집니다."
TEXT_AUTOSTART_REPAIRED = "앱 위치가 바뀌어 자동 실행을 새 위치로 고쳤습니다."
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
