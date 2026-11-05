import logging

from dday_alarm import __version__
from dday_alarm.__main__ import main


def test_main_logs_version_and_exits_cleanly(caplog):
    with caplog.at_level(logging.INFO, logger="dday_alarm"):
        assert main() == 0

    assert __version__ in caplog.text
