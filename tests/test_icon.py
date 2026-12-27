"""앱 아이콘."""

import struct
from pathlib import Path

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor

from dday_alarm.ui.icon import GOAL_COLOR, SIZES, app_icon, draw_icon

ICO = Path(__file__).parent.parent / "scripts" / "DdayAlarm.ico"


@pytest.mark.parametrize("size", [16, 32, 256])
def test_icon_has_clear_corners_and_a_goal_dot(size):
    image = draw_icon(size)

    assert image.pixelColor(0, 0).alpha() < 128
    dot = image.pixelColor(size * 33 // 64, size // 2)
    assert abs(dot.red() - QColor(GOAL_COLOR).red()) < 30
    assert dot.red() > dot.blue()


def test_window_icon_has_exact_small_sizes(qapp):
    assert {(s.width(), s.height()) for s in app_icon().availableSizes()} == {
        (size, size) for size in SIZES
    }
    assert app_icon().actualSize(QSize(16, 16)) == QSize(16, 16)


def test_exe_icon_file_lists_every_size():
    data = ICO.read_bytes()
    _, kind, count = struct.unpack_from("<HHH", data)

    sizes = [data[6 + 16 * index] or 256 for index in range(count)]
    assert kind == 1
    assert sizes == [*SIZES, 128, 256]
