"""끌어다 놓은 데이터를 리소스 후보로 바꾼다. 탐색기의 폴더와 파일, 브라우저의 링크."""

from PySide6.QtCore import QDir, QFileInfo, QMimeData

from dday_alarm.logic import normalize_url
from dday_alarm.models import ResourceType

DropItems = list[tuple[ResourceType, str]]


def dropped_items(mime: QMimeData) -> DropItems:
    """연결할 수 없는 것만 있으면 빈 목록이다. 이때는 놓기를 받지 않는다."""
    items: DropItems = []
    for url in mime.urls():
        if url.isLocalFile():
            path = QDir.toNativeSeparators(url.toLocalFile())
            kind = ResourceType.FOLDER if QFileInfo(path).isDir() else ResourceType.FILE
            items.append((kind, path))
            continue
        link = normalize_url(url.toString())
        if link is not None:
            items.append((ResourceType.URL, link))
    if not items and mime.hasText():
        # 주소창의 글자를 끌어오면 URL이 아니라 텍스트로 온다.
        link = normalize_url(mime.text())
        if link is not None:
            items.append((ResourceType.URL, link))
    unique: DropItems = []
    for item in items:
        if item not in unique:
            unique.append(item)
    return unique
