"""배포용 빌드: PyInstaller로 단일 폴더를 만들고 사용법을 넣어 zip으로 묶는다.

    pip install -e ".[build]"
    python scripts\\build.py

결과: dist\\DdayAlarm-<버전>-win64.zip (압축을 풀면 DdayAlarm\\DdayAlarm.exe)
"""

import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "scripts" / "DdayAlarm.spec"
GUIDE = ROOT / "scripts" / "사용법.txt"
LICENSES = ROOT / "scripts" / "licenses"
DIST = ROOT / "dist"
APP_DIR = DIST / "DdayAlarm"


def version() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from dday_alarm import __version__

    return __version__


def build() -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            str(SPEC),
            "--noconfirm",
            "--clean",
            "--distpath",
            str(DIST),
            "--workpath",
            str(ROOT / "build"),
        ],
        check=True,
    )


def write_guide(app_version: str) -> None:
    text = GUIDE.read_text(encoding="utf-8").replace("{version}", app_version)
    # 메모장이 확실히 UTF-8로 읽도록 BOM을 붙인다.
    (APP_DIR / GUIDE.name).write_text(text, encoding="utf-8-sig")


def copy_licenses() -> None:
    """앱(MIT), Qt/PySide6(LGPL v3, GPL v3를 참조함), Python의 라이선스 전문을 함께 넣는다."""
    target = APP_DIR / "licenses"
    shutil.copytree(LICENSES, target)
    shutil.copy(ROOT / "LICENSE", target / "DdayAlarm-MIT.txt")
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", target / "Python.txt")


def make_zip(app_version: str) -> Path:
    archive = DIST / f"DdayAlarm-{app_version}-win64.zip"
    archive.unlink(missing_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zip_file:
        for path in sorted(APP_DIR.rglob("*")):
            if path.is_file():
                zip_file.write(path, path.relative_to(DIST))
    return archive


def main() -> int:
    app_version = version()
    build()
    write_guide(app_version)
    copy_licenses()
    archive = make_zip(app_version)
    size = sum(path.stat().st_size for path in APP_DIR.rglob("*") if path.is_file())
    print(f"폴더 {size / 1048576:.1f}MB, zip {archive.stat().st_size / 1048576:.1f}MB: {archive}")
    print(f"SHA-256: {hashlib.sha256(archive.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
