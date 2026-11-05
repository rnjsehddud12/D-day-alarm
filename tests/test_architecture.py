import subprocess
import sys

import pytest


@pytest.mark.parametrize("module", ["models", "storage", "logic"])
def test_pure_modules_do_not_load_qt(module):
    # pytest-qt가 이미 PySide6를 올려 두었으므로 새 프로세스에서 확인한다.
    code = f"import sys, dday_alarm.{module}; sys.exit('PySide6' in sys.modules)"

    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
