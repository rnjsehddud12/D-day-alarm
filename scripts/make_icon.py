"""배포용 exe의 아이콘 파일을 만든다. ui/icon.py의 그림을 바꾸면 다시 실행한다.

    python scripts\\make_icon.py

결과: scripts\\DdayAlarm.ico
"""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice

from dday_alarm.ui.icon import SIZES, draw_icon

TARGET = Path(__file__).with_name("DdayAlarm.ico")


def png(size: int) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    draw_icon(size).save(buffer, "PNG")
    return bytes(data)


def main() -> int:
    images = [(size, png(size)) for size in (*SIZES, 128, 256)]
    offset = 6 + 16 * len(images)
    header, body = struct.pack("<HHH", 0, 1, len(images)), b""
    for size, data in images:
        # 폭과 높이 칸은 1바이트라 256은 0으로 적는다.
        side = size % 256
        header += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    TARGET.write_bytes(header + body)
    print(f"{TARGET} ({len(header + body) / 1024:.1f}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
