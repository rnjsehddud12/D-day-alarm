"""진입점: python -m dday_alarm"""

import logging

import PySide6

from dday_alarm import __version__

logger = logging.getLogger("dday_alarm")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logger.info("D-day Alarm %s (PySide6 %s)", __version__, PySide6.__version__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
