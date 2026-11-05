"""폴더, 파일, URL 열기. os.startfile은 이 모듈에만 둔다."""

import logging
import os

from dday_alarm import winapi
from dday_alarm.logic import normalize_url
from dday_alarm.models import Resource, ResourceType

logger = logging.getLogger(__name__)


def resource_exists(resource: Resource) -> bool:
    """클릭할 때만 부른다. 끊긴 네트워크 드라이브는 확인에 몇 초씩 걸릴 수 있다."""
    if resource.type is ResourceType.FOLDER:
        return os.path.isdir(resource.target)
    if resource.type is ResourceType.FILE:
        return os.path.isfile(resource.target)
    return normalize_url(resource.target) is not None


def open_resource(resource: Resource) -> bool:
    """성공 여부를 돌려준다. 열지 못해도 예외로 앱을 죽이지 않는다."""
    if resource.type is ResourceType.URL:
        return _open_url(resource.target)
    try:
        winapi.allow_foreground()
        os.startfile(resource.target)
    except OSError:
        logger.exception("열지 못했습니다: %s", resource.target)
        return False
    return True


def _open_url(target: str) -> bool:
    # 직접 고친 파일의 file:, javascript: 같은 주소는 열지 않는다.
    url = normalize_url(target)
    if url is None:
        return False
    # 메모리를 약 1.7MB 더 쓰는 모듈이라 처음 링크를 열 때 불러온다 (SPEC §10).
    import webbrowser

    try:
        return webbrowser.open(url)
    except (OSError, webbrowser.Error):
        logger.exception("열지 못했습니다: %s", url)
        return False
